package aml

import org.apache.spark.sql.expressions.Window
import org.apache.spark.sql.functions._
import org.apache.spark.sql.{Column, DataFrame}

/** Transaction features. Everything about the past stops one second before the scored transaction. */
object Features {

  /** Triangles go through at most this many counterparties of an account, the earliest ones it dealt with. */
  val MaxDegree = 50

  def currencyMedians(tx: DataFrame, trainEnd: String): DataFrame =
    tx.filter(col("tx_date") <= lit(trainEnd))
      .groupBy(col("payment_currency"))
      .agg(percentile_approx(col("amount_paid").cast("double"), lit(0.5), lit(10000)).as("ccy_median"))

  /** Amounts in different currencies are not comparable; divide by the currency's training median. */
  def withRelativeAmount(tx: DataFrame, medians: DataFrame): DataFrame =
    tx.join(broadcast(medians), Seq("payment_currency"), "left")
      .withColumn("amount_rel", col("amount_paid").cast("double") / coalesce(col("ccy_median"), lit(1.0)))
      .drop("ccy_median")

  /** One row per account and side of a transaction. */
  def ledger(tx: DataFrame): DataFrame = {
    def side(account: String, other: String, out: Int) =
      tx.select(
        col("tx_id"),
        col("epoch"),
        col("tx_date"),
        col(account).as("account"),
        col(other).as("other"),
        lit(out).as("is_out"),
        col("amount_rel")
      )
    side("src", "dst", 1).unionByName(side("dst", "src", 0))
  }

  /** Flags the first contact with each counterparty, ever and per day.
    *
    * A distinct count cannot run over a sliding frame; the sum of these flags can.
    */
  def flagNewCounterparties(ledger: DataFrame): DataFrame = {
    val firstEver = Window.partitionBy("account", "is_out", "other").orderBy("epoch", "tx_id")
    val firstToday = Window.partitionBy("account", "is_out", "other", "tx_date").orderBy("epoch", "tx_id")
    ledger
      .withColumn("new_ever", (row_number().over(firstEver) === 1).cast("int"))
      .withColumn("new_today", (row_number().over(firstToday) === 1).cast("int"))
  }

  /** Whole-day fan-out and fan-in per account, from the same flags as the features. Used for reconciliation.
    */
  def dailyDegree(tx: DataFrame): DataFrame =
    flagNewCounterparties(ledger(tx.withColumn("amount_rel", lit(0.0))))
      .groupBy("account", "tx_date")
      .agg(
        sum(col("is_out") * col("new_today")).as("fan_out"),
        sum((lit(1) - col("is_out")) * col("new_today")).as("fan_in")
      )

  /** Activity of each account before each of its transactions, from running window totals. */
  def accountHistory(ledger: DataFrame): DataFrame = {
    val flagged = flagNewCounterparties(ledger)
    val hist = Window.partitionBy("account").orderBy("epoch").rangeBetween(Window.unboundedPreceding, -1)
    val day =
      Window.partitionBy("account", "tx_date").orderBy("epoch").rangeBetween(Window.unboundedPreceding, -1)
    val out = col("is_out")
    val in = lit(1) - col("is_out")
    def total(c: Column, w: org.apache.spark.sql.expressions.WindowSpec) = coalesce(sum(c).over(w), lit(0))

    flagged.select(
      col("tx_id"),
      col("is_out"),
      total(out, hist).as("hist_out_cnt"),
      total(in, hist).as("hist_in_cnt"),
      total(out * col("new_ever"), hist).as("hist_out_deg"),
      total(in * col("new_ever"), hist).as("hist_in_deg"),
      total(out, day).as("day_out_cnt"),
      total(in, day).as("day_in_cnt"),
      total(out * col("new_today"), day).as("day_out_deg"),
      total(in * col("new_today"), day).as("day_in_deg"),
      total(out * col("amount_rel"), day).as("day_out_amt"),
      total(in * col("amount_rel"), day).as("day_in_amt"),
      (col("epoch") - max(when(out === 1, col("epoch"))).over(hist)).as("secs_since_out"),
      (col("epoch") - max(when(out === 0, col("epoch"))).over(hist)).as("secs_since_in")
    )
  }

  /** How often the same pair, in either direction, was seen before. */
  def pairHistory(tx: DataFrame): DataFrame = {
    val pair = array_sort(array(col("src"), col("dst")))
    val w = Window.partitionBy("pair").orderBy("epoch").rangeBetween(Window.unboundedPreceding, -1)
    val forward = (col("src") === col("pair")(0)).cast("int")
    tx.withColumn("pair", pair)
      .withColumn("forward", forward)
      .withColumn("n_forward", coalesce(sum("forward").over(w), lit(0L)))
      .withColumn("n_all", coalesce(count(lit(1)).over(w), lit(0L)))
      .select(
        col("tx_id"),
        when(col("forward") === 1, col("n_forward"))
          .otherwise(col("n_all") - col("n_forward"))
          .as("pair_prior"),
        when(col("src") === col("dst"), lit(0L))
          .when(col("forward") === 1, col("n_all") - col("n_forward"))
          .otherwise(col("n_forward"))
          .as("reverse_prior")
      )
  }

  /** For a transfer A to B, the number of C with B to C and C to A already seen: the transfer closes a
    * triangle.
    */
  def closedTriangles(tx: DataFrame, maxDegree: Int = MaxDegree): DataFrame = {
    val edges = tx
      .filter(col("src") =!= col("dst"))
      .groupBy("src", "dst")
      .agg(min("epoch").as("first_seen"))
    // Limiting by rank of arrival keeps the join small without looking ahead. Dropping accounts by their
    // final degree would let later transfers change earlier features.
    def earliest(side: String, other: String) = {
      val arrival = Window.partitionBy(side).orderBy("first_seen", other)
      edges
        .withColumn("arrival", row_number().over(arrival))
        .filter(col("arrival") <= maxDegree)
        .drop("arrival")
    }
    val first = earliest("dst", "src")
    val second = earliest("src", "dst")
    val paths = first
      .as("e1")
      .join(second.as("e2"), col("e1.dst") === col("e2.src"))
      .filter(col("e1.src") =!= col("e2.dst"))
      .select(
        col("e2.dst").as("src"),
        col("e1.src").as("dst"),
        greatest(col("e1.first_seen"), col("e2.first_seen")).as("ready")
      )
      .join(edges.select("src", "dst"), Seq("src", "dst"), "left_semi")
    tx.select("tx_id", "src", "dst", "epoch")
      .join(paths, Seq("src", "dst"))
      .filter(col("ready") < col("epoch"))
      .groupBy("tx_id")
      .agg(count(lit(1)).as("closed_triangles"))
  }

  def build(tx: DataFrame, trainEnd: String): DataFrame = {
    val rel = withRelativeAmount(tx, currencyMedians(tx, trainEnd))
    val history = accountHistory(ledger(rel))
    def side(isOut: Int, prefix: String) = {
      val part = history.filter(col("is_out") === isOut).drop("is_out")
      part.select(part.columns.map(c => if (c == "tx_id") col(c) else col(c).as(s"${prefix}_$c")).toSeq: _*)
    }
    rel
      .select(
        col("tx_id"),
        col("ts"),
        col("epoch"),
        col("src"),
        col("dst"),
        col("amount_paid").cast("double").as("amount_paid"),
        col("payment_currency"),
        col("payment_format"),
        col("amount_rel"),
        hour(col("ts")).as("hour"),
        (col("payment_currency") =!= col("receiving_currency")).cast("int").as("cross_currency"),
        (col("from_bank") === col("to_bank")).cast("int").as("same_bank"),
        (col("src") === col("dst")).cast("int").as("self_transfer"),
        col("is_laundering"),
        col("tx_date")
      )
      .join(side(1, "src"), "tx_id")
      .join(side(0, "dst"), "tx_id")
      .join(pairHistory(tx), "tx_id")
      .join(closedTriangles(tx), Seq("tx_id"), "left")
      .withColumn("closed_triangles", coalesce(col("closed_triangles"), lit(0L)))
  }
}
