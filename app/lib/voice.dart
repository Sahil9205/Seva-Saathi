// Hearing stays on the phone. Speaking is the server sentence.

const listenerName = 'device_speech';
const speakerName = 'server_sentence';

Map<String, String> heardRequestBody(String transcript, {String language = 'hi'}) {
  return {'transcript': transcript, 'language': language};
}

String sentenceToSpeak(Map<String, Object?> body) {
  final speaker = body['speaker'];
  final acted = body['acted'];
  final spoken = body['spoken'];
  if (speaker != speakerName || acted != false) {
    throw StateError('The phone speaks only the server sentence.');
  }
  if (spoken is! String || spoken.trim().isEmpty) {
    throw StateError('The server did not send a sentence.');
  }
  return spoken;
}
