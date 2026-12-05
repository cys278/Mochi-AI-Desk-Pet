# 7. Install: a script, not a Homebrew cask (for now)

**Context.** A cask distributes a prebuilt, notarized `.app`. Notarization needs a paid Apple Developer account,
and Mochi's macOS permissions (Screen Recording, Accessibility) are tied to the app's code signature.

**Decision.** `install.sh` clones into `~/.mochi/src` (outside iCloud, which corrupted installed libraries in
testing) and runs `setup.sh`, which builds a small launcher app, keeps it stable across updates so permissions
survive, forces native arm64 (Finder-launched apps can start Python under Rosetta) and isolates the environment
from Anaconda. Every one of those came from a real bug; `mochi doctor` now checks for each.

**Later.** A signed, notarized build would enable `brew install --cask`.
