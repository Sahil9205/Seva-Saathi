import 'package:flutter_test/flutter_test.dart';
import 'package:seva_sathi/voice.dart';

void main() {
  test('listener and speaker names match the server contract', () {
    expect(listenerName, 'device_speech');
    expect(speakerName, 'server_sentence');
  });
}
