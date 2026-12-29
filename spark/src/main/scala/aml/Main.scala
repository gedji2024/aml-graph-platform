package aml

import org.apache.hadoop.fs.{FileSystem, Path}
import org.apache.spark.sql.functions._
import org.apache.spark.sql.{SaveMode, SparkSession}

/** Usage: Main ingest|features ROOT TRAIN_END. ROOT is an HDFS directory. */
object Main {
  def main(args: Array[String]): Unit = {
    if (args.length != 3) sys.error("usage: Main ingest|features ROOT TRAIN_END")
    val (step, root, trainEnd) = (args(0), args(1), args(2))
    val spark = SparkSession
      .builder()
      .appName(s"aml-$step")
      .config("spark.sql.session.timeZone", "UTC")
      .config("spark.sql.parquet.outputTimestampType", "TIMESTAMP_MICROS")
      .getOrCreate()
    try
      step match {
        case "ingest"   => ingest(spark, root)
        case "features" => features(spark, root, trainEnd)
      }
    finally spark.stop()
  }

  private def ingest(spark: SparkSession, root: String): Unit = {
    val raw = Transactions.readRaw(spark, s"$root/raw/HI-Small_Trans.csv").cache()
    val (accepted, rejected) = Transactions.split(Transactions.typed(raw))
    accepted
      .repartition(8, col("tx_date"))
      .sortWithinPartitions("tx_date", "epoch")
      .write
      .mode(SaveMode.Overwrite)
      .partitionBy("tx_date")
      .parquet(s"$root/bronze/transactions")
    rejected.write.mode(SaveMode.Overwrite).parquet(s"$root/bronze/rejected")

    import spark.implicits._
    val patterns = Patterns.parse(spark.read.textFile(s"$root/raw/HI-Small_Patterns.txt").collect().iterator)
    patterns.toDS().coalesce(1).write.mode(SaveMode.Overwrite).parquet(s"$root/bronze/patterns")

    val n = raw.count()
    val a = spark.read.parquet(s"$root/bronze/transactions").count()
    val r = spark.read.parquet(s"$root/bronze/rejected").count()
    require(a + r == n, s"rows lost: $n read, $a accepted, $r rejected")
    report(
      spark,
      root,
      "ingest",
      s"""{"source_rows": $n, "accepted": $a, "rejected": $r, "pattern_rows": ${patterns.size}}"""
    )
  }

  private def features(spark: SparkSession, root: String, trainEnd: String): Unit = {
    val tx = spark.read.parquet(s"$root/bronze/transactions")
    val out = s"$root/gold/features"
    Features
      .build(tx, trainEnd)
      .repartition(8, col("tx_date"))
      .write
      .mode(SaveMode.Overwrite)
      .partitionBy("tx_date")
      .parquet(out)
    val written = spark.read.parquet(out)
    Features.dailyDegree(tx).coalesce(4).write.mode(SaveMode.Overwrite).parquet(s"$root/gold/daily_degree")
    val n = tx.count()
    val f = written.count()
    require(n == f, s"feature rows $f differ from transactions $n")
    val tri = written.filter(col("closed_triangles") > 0).count()
    val rev = written.filter(col("reverse_prior") > 0).count()
    report(
      spark,
      root,
      "features",
      s"""{"rows": $f, "columns": ${written.columns.length}, "closing_a_triangle": $tri, "with_reverse_edge": $rev}"""
    )
  }

  private def report(spark: SparkSession, root: String, name: String, json: String): Unit = {
    println(s"REPORT $name $json")
    val path = new Path(s"$root/reports/$name.json")
    val stream = FileSystem.get(path.toUri, spark.sparkContext.hadoopConfiguration).create(path, true)
    try stream.write((json + "\n").getBytes("UTF-8"))
    finally stream.close()
  }
}
