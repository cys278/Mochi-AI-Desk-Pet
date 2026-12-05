# 4. Push-to-talk instead of a "Hey Mochi" wake word

**Decision.** Voice input only while the mic button is active, using Apple's on-device speech recognition
(`requiresOnDeviceRecognition`).

**Why.** An always-listening microphone in an app that already watches the screen is the wrong privacy and
battery trade-off, and on-device recognition keeps audio on the Mac too.
