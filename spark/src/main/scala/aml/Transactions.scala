package aml

import org.apache.spark.sql.functions._
import org.apache.spark.sql.types._
import org.apache.spark.sql.{DataFrame, SparkSession}

/** Reads the raw AMLworld CSV. The file has two columns called "Account", so the schema is explicit. */
object Transactions {

  val RawSchema: StructType = StructType(
    Seq(
      "ts_raw",
      "from_bank",
      "from_account",
      "to_bank",
      "to_account",
      "amount_received",
      "receiving_currency",
      "amount_paid",
      "payment_currency",
      "payment_format",
      "is_laundering"
    ).map(StructField(_, StringType))
  )

  /** Line order is the only stable key in the source: exact duplicate rows exist. */
  def readRaw(spark: SparkSession, path: String): DataFrame = {
    val raw = spark.read.option("header", "true").schema(RawSchema).csv(path)
    val withId = raw.rdd.zipWithIndex().map { case (row, i) =>
      org.apache.spark.sql.Row.fromSeq(i +: row.toSeq)
    }
    spark.createDataFrame(withId, StructType(StructField("tx_id", LongType, nullable = false) +: RawSchema))
  }

  /** An account number is only unique inside its bank. */
  def typed(raw: DataFrame): DataFrame =
    raw
      .select(
        col("tx_id"),
        expr("try_to_timestamp(ts_raw, 'yyyy/MM/dd HH:mm')").as("ts"),
        col("from_bank"),
        col("to_bank"),
        concat_ws("_", col("from_bank"), col("from_account")).as("src"),
        concat_ws("_", col("to_bank"), col("to_account")).as("dst"),
        expr("try_cast(amount_paid AS DECIMAL(20,6))").as("amount_paid"),
        col("payment_currency"),
        expr("try_cast(amount_received AS DECIMAL(20,6))").as("amount_received"),
        col("receiving_currency"),
        col("payment_format"),
        expr("try_cast(is_laundering AS INT)").as("is_laundering")
      )
      .withColumn("epoch", unix_timestamp(col("ts")))
      .withColumn("tx_date", to_date(col("ts")))

  private val required =
    Seq("ts", "from_bank", "to_bank", "src", "dst", "amount_paid", "amount_received", "payment_format")

  def isValid: org.apache.spark.sql.Column =
    required.map(col(_).isNotNull).reduce(_ && _) &&
      col("amount_paid") > 0 && col("amount_received") > 0 && coalesce(
        col("is_laundering").isin(0, 1),
        lit(false)
      )

  /** (accepted, rejected). Null checks make the condition null, hence the coalesce. */
  def split(df: DataFrame): (DataFrame, DataFrame) = {
    val ok = coalesce(isValid, lit(false))
    (df.filter(ok), df.filter(!ok))
  }
}
