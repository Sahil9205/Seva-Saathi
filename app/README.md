# SevaSaathi phone

The mic uses the phone's on-device speech recognizer. Audio is not uploaded. The app speaks only the `spoken` sentence from `POST /api/v1/journeys/{id}/heard`.

The server, token, and journey id sit behind the tune icon. The emulator reaches a local API at `http://10.0.2.2:8000`.

```text
flutter test
flutter run
```
