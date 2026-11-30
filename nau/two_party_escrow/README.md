# Scalus 1.5.0 two-party escrow

Alexander Nemish wrote this build for the `Scalus_1.5.0_nau` submission in
[UPLC-CAPE #277](https://github.com/IntersectMBO/UPLC-CAPE/pull/277).
It compiles `TwoPartyEscrowValidator.scala` from
[scalus3/scalus](https://github.com/scalus3/scalus) at
`7f0d171797f0d705fef5bef38caa968116b45e65`. Scala CLI fetches the Scalus
1.5.0 library and compiler plugin from Maven Central.

From this repository's root, run the following with Scala CLI and JDK 17 or later.

```sh
git clone https://github.com/scalus3/scalus /tmp/scalus
git -C /tmp/scalus checkout --detach 7f0d171797f0d705fef5bef38caa968116b45e65
scala-cli run nau/two_party_escrow \
  /tmp/scalus/scalus-examples/jvm/src/main/scala/scalus/examples/cape/twopartyescrow/TwoPartyEscrowValidator.scala \
  -- /tmp/two_party_escrow.uplc
```

The build prints `1040 bytes`. To compare the text with the CAPE submission,
run `pretty-uplc /tmp/two_party_escrow.uplc` from the UPLC-CAPE dev shell.
