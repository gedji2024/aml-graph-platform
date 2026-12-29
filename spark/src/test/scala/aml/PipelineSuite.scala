package aml

import org.apache.spark.sql.functions._
import org.apache.spark.sql.{DataFrame, Row, SparkSession}

class PipelineSuite extends munit.FunSuite {
  private lazy val spark: SparkSession = SparkSession
    .builder()
    .master("local[2]")
    .config("spark.ui.enabled", "false")
    .config("spark.sql.shuffle.partitions", "2")
    .config("spark.sql.session.timeZone", "UTC")
    .getOrCreate()

  override def afterAll(): Unit = spark.stop()

  /** Each row is "time,src,dst,amount"; all in one bank and one currency. */
  private def tx(rows: String*): DataFrame = {
    val raw = rows.zipWithIndex.map { case (r, i) =>
      val f = r.split(",")
      val (t, s, d, a) = (f(0), f(1), f(2), f(3))
      Row(i.toLong, s"2022/09/$t", "1", s, "1", d, a, "Euro", a, "Euro", "ACH", "0")
    }
    val schema = org.apache.spark.sql.types.StructType(
      org.apache.spark.sql.types.StructField("tx_id", org.apache.spark.sql.types.LongType) +:
        Transactions.RawSchema.fields
    )
    Transactions.typed(spark.createDataFrame(spark.sparkContext.parallelize(rows.indices.map(raw)), schema))
  }

  private def features(rows: String*): Map[Long, Row] =
    Features.build(tx(rows: _*), "2022-09-30").collect().map(r => r.getAs[Long]("tx_id") -> r).toMap

  private def long(r: Row, c: String): Long = r.getAs[Any](c).toString.toLong

  test("pattern file blocks are parsed with their typology") {
    val text = """BEGIN LAUNDERING ATTEMPT - FAN-OUT:  Max 16-degree Fan-Out
                 |2022/09/01 00:06,021174,800737690,012,80011F990,2848.96,Euro,2848.96,Euro,ACH,1
                 |END LAUNDERING ATTEMPT - FAN-OUT
                 |
                 |BEGIN LAUNDERING ATTEMPT - STACK
                 |2022/09/01 01:00,1,A,2,B,1.00,Euro,2.00,Euro,ACH,1
                 |END LAUNDERING ATTEMPT - STACK""".stripMargin
    val rows = Patterns.parse(text.linesIterator)
    assertEquals(rows.map(r => (r.attempt_id, r.typology)), Vector((1, "FAN-OUT"), (2, "STACK")))
    assertEquals(rows(1).amount_paid, "2.00")
  }

  test("bad rows are rejected, not dropped") {
    val df = tx("01 00:00,A,B,10", "01 00:01,A,B,abc", "xx 00:01,A,B,5", "01 00:02,A,B,-3")
    val (ok, bad) = Transactions.split(df)
    assertEquals((ok.count(), bad.count()), (1L, 3L))
  }

  test("history excludes the current minute and everything after it") {
    val f = features("01 00:00,A,B,10", "01 00:01,A,C,10", "01 00:01,A,D,10", "01 00:02,A,B,10")
    assertEquals(long(f(0), "src_hist_out_cnt"), 0L)
    assertEquals(long(f(1), "src_hist_out_cnt"), 1L)
    assertEquals(long(f(2), "src_hist_out_cnt"), 1L)
    assertEquals(long(f(3), "src_hist_out_cnt"), 3L)
  }

  test("degree counts distinct counterparties and the daily one resets") {
    val f = features(
      "01 00:00,A,B,1",
      "01 00:01,A,B,1",
      "01 00:02,A,C,1",
      "01 00:03,A,B,1",
      "02 00:00,A,B,1",
      "02 00:01,A,D,1"
    )
    assertEquals(long(f(3), "src_hist_out_deg"), 2L)
    assertEquals(long(f(4), "src_day_out_deg"), 0L)
    assertEquals(long(f(5), "src_day_out_deg"), 1L)
    assertEquals(long(f(5), "pair_prior"), 0L)
    assertEquals(long(f(4), "pair_prior"), 3L)
  }

  test("reverse edge and triangle are seen only once they exist") {
    val f = features("01 00:00,A,B,1", "01 00:01,B,C,1", "01 00:02,C,A,1", "01 00:03,B,A,1")
    assertEquals(long(f(2), "closed_triangles"), 1L)
    assertEquals(long(f(0), "closed_triangles"), 0L)
    assertEquals(long(f(3), "reverse_prior"), 1L)
    assertEquals(long(f(0), "reverse_prior"), 0L)
  }

  test("later transactions never change earlier features") {
    val rows = Seq("01 00:00,A,B,5", "01 00:05,B,C,5", "01 00:09,C,A,5", "02 00:09,A,B,5")
    val short = features(rows: _*)
    val longer = features(rows ++ Seq("03 00:00,A,Z,5", "03 00:01,C,A,5", "03 00:02,B,A,5"): _*)
    short.keys.foreach(k => assertEquals(longer(k), short(k)))
  }

  test("becoming busy later does not erase an earlier triangle") {
    val rows = Seq("01 00:00,A,B,1", "01 00:01,B,C,1", "01 00:02,C,A,1")
    val later = Seq("02 00:00,B,D,1", "02 00:01,B,E,1", "02 00:02,F,B,1", "02 00:03,G,B,1")
    def closed(r: Seq[String]) =
      Features
        .closedTriangles(tx(r: _*), 2)
        .collect()
        .map(x => long(x, "tx_id") -> long(x, "closed_triangles"))
        .toMap
    assertEquals(closed(rows), Map(2L -> 1L))
    assertEquals(closed(rows ++ later), Map(2L -> 1L))
  }

  test("summed first-contact flags equal a distinct count") {
    val t = tx("01 00:00,A,B,1", "01 00:01,A,B,1", "01 00:02,A,C,1", "01 00:03,D,B,1", "02 00:00,A,B,1")
    val got = Features.dailyDegree(t).select("account", "tx_date", "fan_out").filter(col("fan_out") > 0)
    val want = t.groupBy(col("src").as("account"), col("tx_date")).agg(countDistinct("dst").as("fan_out"))
    assertEquals(got.collect().map(_.toString).toSet, want.collect().map(_.toString).toSet)
  }

  test("currency median uses training days only") {
    val m = Features.currencyMedians(tx("01 00:00,A,B,10", "05 00:00,A,B,1000"), "2022-09-02")
    assertEquals(m.select(col("ccy_median")).head().getDouble(0), 10.0)
  }
}
