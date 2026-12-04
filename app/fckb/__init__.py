"""fckbroker-de: self-hosted helper for GDPR requests to data brokers, for people living in Germany.

Inspired by f-ck_data_brokers (MIT), but deliberately built differently:
  * a small allowlist relevant to Germany instead of 1,600 US registry entries
  * every recipient needs an approval (German ones optionally in bulk); a changed contact resets it
  * no automatic list updates, no telemetry, no external requests
  * sending is off by default: drafts, .eml files and mailto links
  * letters in German, citing the GDPR (Art. 15 / 17 / 21)
"""

VERSION = '0.2.5'
