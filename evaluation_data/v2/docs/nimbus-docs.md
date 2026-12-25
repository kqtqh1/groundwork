# Nimbus DB documentation, version 4.2

## Overview

Nimbus DB is a key-value and document database for small and medium workloads. It runs as a single server process or as a primary with read replicas. Data is stored on local disk in an append-only log with periodic compaction. Clients connect over TCP using the Nimbus wire protocol, version 2 or 3. This documentation covers version 4.2. Older versions have their own documentation set. Commands in this guide assume a Linux server; Windows and macOS builds behave the same unless noted.

## Installation

Download the package for your platform from the releases page and verify the checksum. The server needs at least 2 GB of memory and a filesystem that supports atomic renames. Run nimbus init to create the data directory, then nimbus start to launch the server. The package installs a system service that starts Nimbus DB at boot. Containers should mount the data directory as a volume so data survives restarts. Upgrading in place keeps your data; read the upgrade notes first.

## Network settings

Nimbus DB listens on port 7400 by default. Change the client port with NIMBUS_PORT or the port key in nimbus.toml. The metrics endpoint listens on port 9400 and serves Prometheus text format. The replication listener uses port 7401 between primary and replicas. Bind to a specific interface with NIMBUS_BIND; the default binds to all interfaces. Firewalls must allow the client port for applications and the replication port between nodes.

## Connections

Each server accepts up to 500 concurrent connections. Idle connections are closed after 30 minutes without traffic. Client libraries keep a pool of connections; size the pool below the server limit. Each connection uses about 256 KB of memory on the server. When the limit is reached, new clients receive a busy error and should retry with backoff. Administrative connections from the local socket are not counted against the limit.

## Security

Set NIMBUS_TLS=on to require encrypted client connections. Certificates are read from the paths in NIMBUS_TLS_CERT and NIMBUS_TLS_KEY. Users authenticate with a password or a client certificate. Roles grant read, write or admin rights on each keyspace. Audit logging records logins, role changes and schema changes. Passwords are stored as salted hashes; Nimbus DB never logs them.

## Snapshots and backups

Snapshots are written every 15 minutes and kept for 7 days. A snapshot is a consistent copy of all keyspaces at one point in time. Change the schedule with snapshot_interval in nimbus.toml. Run nimbus snapshot now to take an extra snapshot before maintenance. Copy snapshots to another machine or object storage for off-site backups. Restoring a snapshot replaces the current data, so stop writes first.

## Query planner

The planner chooses between index scans and full scans using table statistics. The query planner caches prepared statements for 10 minutes. Statistics are refreshed automatically after large writes. Use EXPLAIN to see the plan chosen for a query. Queries that run longer than 2 seconds are written to the slow query log. Hints can force an index when the statistics are misleading.

## Wire protocol

Clients and server negotiate the protocol version when the connection opens. Protocol version 3 adds streaming results and request cancellation. Protocol version 2 remains supported for older client libraries. Version 4.2 removed support for the legacy v1 wire protocol. Clients that still use the legacy protocol must upgrade their library before connecting. Messages are length-prefixed and encoded with MessagePack.

## Replication

A primary streams its write log to one or more read replicas. Replicas apply changes in order and can serve read-only queries. Replication lag is reported in the metrics endpoint as nimbus_replica_lag_seconds. If the primary fails, promote a replica with nimbus promote. Replicas must run the same minor version as the primary. Writes sent to a replica are rejected with a read-only error.

## Logging

Logs rotate daily and are compressed after 3 days. Set the level with NIMBUS_LOG_LEVEL to error, warn, info or debug. Logs are written to the logs folder inside the data directory. Each line is a JSON object with a timestamp, level and message. Debug logging is verbose and should only be enabled while investigating a problem. Send logs to a central system by tailing the files or by enabling syslog output.

## Limits

Keys can be up to 1 KB long. Values can be up to 16 MB. A single transaction can change up to 10,000 keys. A server can hold up to 4,096 keyspaces. Queries return at most 100,000 rows unless streaming is used. Index names can be up to 128 characters long.

## Troubleshooting

If the server will not start, check the log for a data directory lock left by a crashed process. A busy error means the connection limit is reached; check for connection leaks in the application. Slow startup after a crash is normal while the write log is replayed. Disk full errors stop all writes until space is freed. Clock differences between primary and replicas make lag figures unreliable. Contact support with the output of nimbus diagnose when you open a ticket.

## Revision history

- Revision 1.0, 1 January 2015: editorial changes throughout.
- Revision 1.1, 6 February 2015: aligned terms with the glossary.
- Revision 1.2, 11 March 2015: updated contact details.
- Revision 1.3, 16 April 2015: reviewed by the legal team with no changes.
- Revision 1.4, 21 May 2015: added examples.
- Revision 1.5, 26 June 2015: updated the table of contents.
- Revision 2.0, 3 July 2016: updated references to other documents.
- Revision 2.1, 8 August 2016: clarified wording in the introduction.
- Revision 2.2, 13 September 2016: removed outdated screenshots.
- Revision 2.3, 18 October 2016: reorganized sections for easier reading.
- Revision 2.4, 23 November 2016: added an accessibility statement.
- Revision 2.5, 28 December 2016: corrected typographical errors.
- Revision 3.0, 5 January 2017: editorial changes throughout.

## Revision history (part 2)

- Revision 3.1, 10 February 2017: aligned terms with the glossary.
- Revision 3.2, 15 March 2017: updated contact details.
- Revision 3.3, 20 April 2017: reviewed by the legal team with no changes.
- Revision 3.4, 25 May 2017: added examples.
- Revision 3.5, 2 June 2017: updated the table of contents.
- Revision 4.0, 7 July 2018: updated references to other documents.
- Revision 4.1, 12 August 2018: clarified wording in the introduction.
- Revision 4.2, 17 September 2018: removed outdated screenshots.
- Revision 4.3, 22 October 2018: reorganized sections for easier reading.
- Revision 4.4, 27 November 2018: added an accessibility statement.
- Revision 4.5, 4 December 2018: corrected typographical errors.
- Revision 5.0, 9 January 2019: editorial changes throughout.
- Revision 5.1, 14 February 2019: aligned terms with the glossary.

## Revision history (part 3)

- Revision 5.2, 19 March 2019: updated contact details.
- Revision 5.3, 24 April 2019: reviewed by the legal team with no changes.
- Revision 5.4, 1 May 2019: added examples.
- Revision 5.5, 6 June 2019: updated the table of contents.

## Configuration reference

- NIMBUS_DATA_DIR: path of the data directory.
- NIMBUS_LOG_LEVEL: minimum level written to the log.
- NIMBUS_MAX_MEMORY: memory ceiling for caches, in megabytes.
- NIMBUS_BIND: network interface to bind.
- NIMBUS_COMPACTION_THREADS: number of background compaction threads.
- NIMBUS_WAL_SYNC: when the write log is flushed to disk: always, batch or off.
- NIMBUS_SLOW_QUERY_MS: threshold for the slow query log.
- NIMBUS_AUDIT: set to on to enable the audit log.
- NIMBUS_REPLICA_OF: address of the primary to follow.
- NIMBUS_READ_ONLY: start the server in read-only mode.
- NIMBUS_METRICS: set to off to disable the metrics endpoint.
- NIMBUS_KEYSPACE_DEFAULT: keyspace used when a client does not choose one.
- NIMBUS_TX_TIMEOUT: seconds before an open transaction is aborted.
- NIMBUS_STATS_SAMPLE: rows sampled when refreshing planner statistics.

## Configuration reference (part 2)

- NIMBUS_TIMEZONE: time zone used in log timestamps.
- NIMBUS_INDEX_BUILD_THREADS: threads used to build indexes.
- NIMBUS_COMPRESSION: compression for stored values: none, lz4 or zstd.
- NIMBUS_ADMIN_SOCKET: path of the local administrative socket.
- NIMBUS_SYSLOG: set to on to copy log lines to syslog.
- NIMBUS_PASSWORD_MIN: minimum password length for new users.

## Command reference

- nimbus init creates an empty data directory.
- nimbus start starts the server.
- nimbus stop stops the server after finishing open requests.
- nimbus status prints uptime, version and replication state.
- nimbus promote turns a replica into a primary.
- nimbus compact runs compaction immediately.
- nimbus users lists users and their roles.
- nimbus grant gives a role to a user.
- nimbus revoke removes a role from a user.
- nimbus keyspaces lists keyspaces and their sizes.
- nimbus diagnose collects logs and settings for support.
- nimbus import loads data from a JSON lines file.
- nimbus export writes a keyspace to a JSON lines file.
- nimbus explain shows the plan for a query.
- nimbus verify checks data files for corruption.
- nimbus rotate-logs starts a new log file immediately.
- nimbus version prints the version.

## Error reference

- NDB-1000: the key is longer than the limit.
- NDB-1011: the value is larger than the limit.
- NDB-1022: the transaction changed too many keys.
- NDB-1033: the keyspace does not exist.
- NDB-1044: the user lacks the required role.
- NDB-1055: the password is wrong.
- NDB-1066: the certificate has expired.
- NDB-1077: the server is in read-only mode.
- NDB-1088: the write log is full.
- NDB-1099: the disk is full.
- NDB-1110: the query timed out.
- NDB-1121: the transaction was aborted after a conflict.
- NDB-1132: the index is still being built.
- NDB-1143: the replica is too far behind.
- NDB-1154: the request was cancelled by the client.
- NDB-1165: the configuration file could not be parsed.
- NDB-1176: the data directory is locked by another process.
- NDB-1187: a snapshot is already running.
- NDB-1198: the restore source is not a valid snapshot.

## Error reference (part 2)

- NDB-1209: the statement is not valid.
