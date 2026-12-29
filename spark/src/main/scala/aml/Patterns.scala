package aml

/** One laundering transaction listed in the simulator's pattern file. */
case class PatternRow(
    attempt_id: Int,
    typology: String,
    ts_raw: String,
    from_bank: String,
    from_account: String,
    to_bank: String,
    to_account: String,
    amount_paid: String
)

/** Parses HI-Small_Patterns.txt: blocks of CSV rows between BEGIN and END markers. */
object Patterns {
  private val Begin = """BEGIN LAUNDERING ATTEMPT - ([A-Z-]+).*""".r

  def parse(lines: Iterator[String]): Vector[PatternRow] = {
    var attempt = 0
    var typology = Option.empty[String]
    val out = Vector.newBuilder[PatternRow]
    lines.map(_.trim).filter(_.nonEmpty).foreach {
      case Begin(name) =>
        attempt += 1
        typology = Some(name)
      case line if line.startsWith("END") => typology = None
      case line                           =>
        val f = line.split(",")
        typology.foreach(t => out += PatternRow(attempt, t, f(0), f(1), f(2), f(3), f(4), f(7)))
    }
    out.result()
  }
}
