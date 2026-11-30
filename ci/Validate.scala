package ci

import java.nio.file.{Files, Path}
import scalus.uplc.{Term, UplcParser}

object Validate:
    private def checkScope(term: Term, bound: Set[String]): Unit = term match
        case node: Term.Var =>
            require(bound.contains(node.name.name), s"Free variable: ${node.name.name}")
        case node: Term.LamAbs => checkScope(node.term, bound + node.name)
        case node: Term.Apply =>
            checkScope(node.f, bound)
            checkScope(node.arg, bound)
        case node: Term.Delay => checkScope(node.term, bound)
        case node: Term.Force => checkScope(node.term, bound)
        case node: Term.Constr => node.args.foreach(checkScope(_, bound))
        case node: Term.Case =>
            checkScope(node.arg, bound)
            node.cases.foreach(checkScope(_, bound))
        case _: Term.Const | _: Term.Builtin => ()
        case leaf => require(leaf.productPrefix == "Error", s"Unknown term: ${leaf.productPrefix}")

    def main(paths: Array[String]): Unit =
        require(paths.nonEmpty, "No programs supplied")
        val parser = new UplcParser()
        for path <- paths do
            try
                val program = parser.parseProgram(Files.readString(Path.of(path)))
                    .fold(message => throw new IllegalArgumentException(message), identity)
                checkScope(program.term, Set.empty)
                println(s"Validated $path")
            catch
                case error: IllegalArgumentException =>
                    throw new IllegalArgumentException(s"$path: ${error.getMessage}", error)
