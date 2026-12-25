# Nimbus DB release announcement, March 2026

## Introducing the spring release

Today we are shipping the spring release of Nimbus DB, our largest update in two years. It focuses on throughput, simpler operations and a cleaner security story. Thank you to everyone who tested the preview builds and reported issues. Packages are available now for Linux, Windows and macOS. Container images are published under the usual tags. Read on for the highlights, then see the upgrade guide before you update production servers.

## A new default port

With this release, Nimbus DB now listens on port 7410 by default to avoid conflicts. Existing installations that set the port explicitly keep their configured value. Client libraries released this month try the new default first. Update firewall rules if you relied on the old default. The metrics and replication ports are unchanged. The change only affects new installations and configurations without a port setting.

## More connections, less memory

Connection limits rise to 800 per server. Each connection now uses about 40 percent less memory on the server. Connection setup is faster because authentication results are cached for the session. Idle connections are still closed after 30 minutes. Applications with very large pools should still size them below the server limit. We measured these figures on an eight-core test server.

## Faster writes

Write throughput improved by up to 35 percent in our benchmarks. Compaction now runs in the background with lower priority. Large transactions no longer block readers while they commit. The write log is flushed in groups, which reduces disk operations. Most workloads see the gain without configuration changes. Benchmarks used the public test suite on default settings.

## Backups

Snapshots still run every 15 minutes. Snapshots now compress by default, which saves about half of the disk space. A new command verifies a snapshot without restoring it. Off-site copies can be uploaded directly to object storage. Restores are up to twice as fast for large keyspaces. The snapshot format is backward compatible with earlier releases.

## Security improvements

Certificate reloading no longer requires a server restart. Audit logs now record failed logins with the client address. Password hashing uses a stronger algorithm for new and changed passwords. Role changes take effect immediately on open connections. We completed an external security review before the release. Thanks to the researchers who reported issues through our disclosure program.

## Deprecations

The legacy v1 protocol will be removed in a later release. Protocol version 2 is supported, and version 3 is recommended for new clients. The old text-based admin console is deprecated in favour of the new command-line tool. Configuration keys renamed in this release still work but log a warning. Deprecated features stay for at least two releases before removal. Check the warnings in your server log before upgrading.

## Community

Our team celebrated the launch with a hackathon in Lisbon. More than 60 contributors sent changes for this release. Our next community meetup will be held online in May. We also sponsored a student workshop on database internals in Porto. The forum is the best place to ask questions and share feedback. New contributors can start with issues labelled good first issue.

## Upgrade guide

Back up your data and take a snapshot before upgrading. Upgrade replicas first, then the primary. Check that client libraries support the version you are upgrading to. Read the configuration warnings in the log after the first start. Rolling back is supported by restoring the snapshot taken before the upgrade. Contact support if an upgrade fails partway through.

## What comes next

We are working on point-in-time recovery for the next release. Query hints will become available in the SQL-like query language. We plan to publish a long-term support schedule this summer. Better observability, with traces for slow queries, is also on the roadmap. Dates are estimates and may change. Tell us on the forum which features matter most to you.

## Performance details

Read latency at the 99th percentile dropped from 4.1 to 2.7 milliseconds in our tests. Startup after a clean shutdown is now under one second for most data sets. Memory use during compaction is capped at a configurable limit. Index builds run in parallel across available cores. Full results and the test scripts are in the benchmarks repository. Your results will vary with hardware and workload.

## Thank you

This release was made by a small core team and a generous community. Special thanks to the companies that ran early builds in staging. Documentation for this release is being updated over the coming weeks. Report problems on the issue tracker with your version and platform. Happy upgrading. The Nimbus DB team.

## Full changelog

- Fixed a memory leak in the query planner.
- Fixed a rare crash on shutdown in the query planner.
- Fixed wrong error messages in the query planner.
- Fixed slow startup in the query planner.
- Fixed a race condition in the query planner.
- Fixed a memory leak in replication.
- Fixed a rare crash on shutdown in replication.
- Fixed wrong error messages in replication.
- Fixed slow startup in replication.
- Fixed a race condition in replication.
- Fixed a memory leak in the admin tool.
- Fixed a rare crash on shutdown in the admin tool.
- Fixed wrong error messages in the admin tool.
- Fixed slow startup in the admin tool.
- Fixed a race condition in the admin tool.
- Fixed a memory leak in compaction.
- Fixed a rare crash on shutdown in compaction.
- Fixed wrong error messages in compaction.
- Fixed slow startup in compaction.

## Full changelog (part 2)

- Fixed a race condition in compaction.
- Fixed a memory leak in the import tool.
- Fixed a rare crash on shutdown in the import tool.
- Fixed wrong error messages in the import tool.
- Fixed slow startup in the import tool.
- Fixed a race condition in the import tool.
- Fixed a memory leak in audit logging.
- Fixed a rare crash on shutdown in audit logging.
- Fixed wrong error messages in audit logging.
- Fixed slow startup in audit logging.
- Fixed a race condition in audit logging.
- Fixed a memory leak in index builds.
- Fixed a rare crash on shutdown in index builds.
- Fixed wrong error messages in index builds.
- Fixed slow startup in index builds.
- Fixed a race condition in index builds.

## Benchmark results

- Workload A (90 percent reads): 33,000 operations per second before, 41,000 after.
- Workload B (50 percent reads): 21,000 operations per second before, 27,000 after.
- Workload C (write heavy): 12,000 operations per second before, 16,000 after.
- Workload D (range scans): 8,000 operations per second before, 10,000 after.
- Workload E (small values): 40,000 operations per second before, 52,000 after.
- Workload F (large values): 3,000 operations per second before, 4,000 after.
- Workload G (bulk import): 55,000 operations per second before, 71,000 after.
- Workload H (secondary index lookups): 18,000 operations per second before, 23,000 after.
- Workload I (time series inserts): 26,000 operations per second before, 35,000 after.
- Workload J (mixed transactions): 9,000 operations per second before, 12,000 after.

## Benchmark results (part 2)

- Workload K (document updates): 14,000 operations per second before, 19,000 after.
- Workload L (counter increments): 37,000 operations per second before, 49,000 after.

## Contributors

- Ana Abad
- Ben Dimaculangan
- Carla Garcia
- Dev Jansen
- Elena Mwangi
- Femi Patel
- Gus Santos
- Hana Bautista
- Ivan Evans
- Joy Haddad
- Kai Kowalski
- Lea Nakamura
- Ana Quinn
- Ben Tan
- Carla Chen
- Dev Fischer
- Elena Ito
- Femi Lopez
- Gus Osei
- Hana Reyes
- Ivan Abad
- Joy Dimaculangan
- Kai Garcia
- Lea Jansen
- Ana Mwangi
- Ben Patel
- Carla Santos
- Dev Bautista
- Elena Evans
- Femi Haddad
- Gus Kowalski
- Hana Nakamura
- Ivan Quinn
- Joy Tan
- Kai Chen
- Lea Fischer
- Ana Ito
- Ben Lopez
- Carla Osei
- Dev Reyes
- Elena Abad
- Femi Dimaculangan
- Gus Garcia
- Hana Jansen
- Ivan Mwangi
- Joy Patel
- Kai Santos
- Lea Bautista
- Ana Evans
- Ben Haddad
- Carla Kowalski
- Dev Nakamura
- Elena Quinn
- Femi Tan
- Gus Chen
- Hana Fischer
- Ivan Ito
- Joy Lopez
- Kai Osei
- Lea Reyes
- Ana Abad
- Ben Dimaculangan
- Carla Garcia
- Dev Jansen

## Contributors (part 2)

- Elena Mwangi
- Femi Patel
- Gus Santos
- Hana Bautista
- Ivan Evans
- Joy Haddad
- Kai Kowalski
- Lea Nakamura
- Ana Quinn
- Ben Tan
- Carla Chen
- Dev Fischer
- Elena Ito
- Femi Lopez
- Gus Osei
- Hana Reyes
- Ivan Abad
- Joy Dimaculangan
- Kai Garcia
- Lea Jansen
- Ana Mwangi
- Ben Patel
- Carla Santos
- Dev Bautista
- Elena Evans
- Femi Haddad
- Gus Kowalski
- Hana Nakamura
- Ivan Quinn
- Joy Tan
- Kai Chen
- Lea Fischer
- Ana Ito
- Ben Lopez
- Carla Osei
- Dev Reyes
