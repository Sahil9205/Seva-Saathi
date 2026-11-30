import 'package:material_ui/material_ui.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:seva_sathi/voice.dart';
import 'package:seva_sathi/voice_screen.dart';

void main() {
  test('the request body is words only', () {
    final body = heardRequestBody('income certificate chahiye');
    expect(body.keys, ['transcript', 'language']);
    expect(body['transcript'], 'income certificate chahiye');
    expect(body.containsKey('audio'), isFalse);
    expect(body.containsKey('audio_base64'), isFalse);
  });

  test('the phone speaks the server sentence and nothing it invented', () {
    final spoken = sentenceToSpeak({
      'speaker': speakerName,
      'acted': false,
      'spoken': 'Income certificate, Delhi. Eligibility is not decided yet.',
    });
    expect(spoken, contains('Eligibility is not decided yet.'));
    expect(
      () => sentenceToSpeak({
        'speaker': 'cloud_model',
        'acted': false,
        'spoken': 'You are eligible.',
      }),
      throwsStateError,
    );
    expect(
      () => sentenceToSpeak({
        'speaker': speakerName,
        'acted': true,
        'spoken': 'Submitted.',
      }),
      throwsStateError,
    );
  });

  testWidgets('the screen shows the server line and the heard words', (tester) async {
    await tester.pumpWidget(
      const MaterialApp(
        home: VoiceScreen(
          spoken: 'Yeh jaankari verify nahi hui hai.',
          heard: 'income certificate chahiye',
          note: 'Awaaz is phone pe rehti hai.',
          listening: false,
          onMic: _noop,
        ),
      ),
    );
    expect(find.text('Yeh jaankari verify nahi hui hai.'), findsOneWidget);
    expect(find.text('income certificate chahiye'), findsOneWidget);
    expect(find.text('0'), findsNothing);
  });
}

void _noop() {}
