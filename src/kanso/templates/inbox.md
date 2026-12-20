# Escalations

Append-only. kanso adds one line per escalation — misalignment, repeated certification
failure, a passing certificate that could not be composed, a hypothesis written for a lane
that stopped learning — and `kanso inbox` lists the unread ones. Each entry is a single
unchecked-checkbox line carrying an id, a timestamp, the kind, its subject, a summary and
the actions available.

`kanso inbox ack <id>` marks an entry read. Acknowledging is never an approval, and kanso
deploys nothing: no entry's action moves capital.
