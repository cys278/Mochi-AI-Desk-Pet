# 6. Field-level encryption, key in the Keychain

**Decision.** Encrypt the sensitive columns (titles, URLs, screen text, summaries, memory documents) with
Fernet; store a random key in the macOS Keychain. Decrypt transparently in the SQLite row factory so the rest
of the code is unchanged; plaintext from older versions is read as-is and migrated once in the background.

**Rejected.** SQLCipher (needs a custom SQLite build, painful to ship on stock Python), and relying only on
FileVault (doesn't cover copies, backups or other user accounts).

**Limits.** Column metadata (timestamps, app names, categories) stays plaintext so queries and indexes work.
Malware running as the user could read the Keychain item; no local design prevents that.
