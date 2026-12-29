ThisBuild / scalaVersion := "2.13.16"
ThisBuild / version := "0.1.0"

lazy val root = (project in file("."))
  .settings(
    name := "aml-spark",
    libraryDependencies ++= Seq(
      "org.apache.spark" %% "spark-sql" % "4.0.5" % Provided,
      "org.scalameta" %% "munit" % "1.3.7" % Test
    ),
    scalacOptions ++= Seq("-deprecation", "-feature", "-Xlint", "-Werror"),
    Test / fork := true,
    Test / parallelExecution := false,
    Test / testOptions += Tests.Argument(new TestFramework("munit.Framework"), "+l"),
    Test / javaOptions ++= Seq("-Xmx1500m") ++ Seq(
      "java.base/java.lang",
      "java.base/java.lang.invoke",
      "java.base/java.net",
      "java.base/java.nio",
      "java.base/java.util",
      "java.base/java.util.concurrent",
      "java.base/sun.nio.ch",
      "java.base/sun.util.calendar",
      "java.base/sun.security.action"
    ).flatMap(p => Seq("--add-opens", s"$p=ALL-UNNAMED"))
  )
