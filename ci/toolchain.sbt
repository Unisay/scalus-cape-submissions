val ciToolchain = taskKey[Unit]("Print the resolved Scala and Scalus artifacts")

ciToolchain := {
  println(s"CI-SCALA ${scalaVersion.value}")
  val classpath = (Compile / dependencyClasspath).value.map(_.data)
  val plugins = (Compile / scalacOptions).value.filter(_.startsWith("-Xplugin:")).flatMap(
    _.stripPrefix("-Xplugin:").split(java.io.File.pathSeparator)
  ).map(file)
  val compiler = scalaInstance.value.compilerJars.toSeq
  val modules = update.value.configurations.flatMap(_.modules)
    .filterNot(_.evicted)
    .flatMap(report => report.artifacts.map { case (_, jar) => jar -> report.module })
    .toMap
  for ((role, files) <- Seq("classpath" -> classpath, "plugin" -> plugins, "compiler" -> compiler);
       jar <- files;
       module <- modules.get(jar);
       if module.organization == "org.scalus" || module.name == "scala3-compiler_3") {
    println(s"CI-ARTIFACT $role ${module.organization} ${module.name} ${module.revision}")
  }
}
