# NEXUS security model — current limits

Only fixed, public read-only built-ins and an explicitly registered bundled reference echo tool use the narrow dispatcher. It rejects disabled tools and validates fixed input models. It does not authenticate agents or authorize private application services. Existing approval, privacy, agent and workflow checks remain on their original paths.

The reference server runs using a fixed interpreter/module after a source-hash check, a one-shot SDK connection and an overall timeout. It is not an OS sandbox. The SDK supplies its standard inherited Windows environment keys in addition to explicitly supplied values; production credential variables are not intentionally forwarded. Hash checks do not prevent a local attacker able to change code or race launch. Remote MCP, arbitrary commands and unreviewed plugin execution are not enabled.

State coordination is in-process; cross-process races remain open. No claim is made that in-process Python operations can always be cancelled or that the loopback API proves human presence. Private tool integration, same-machine threat mitigation, generalized limits, approval enforcement and cross-worker tests remain required.
