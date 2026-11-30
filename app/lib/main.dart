import 'dart:convert';
import 'dart:io';

import 'package:material_ui/material_ui.dart';
import 'package:flutter_tts/flutter_tts.dart';
import 'package:speech_to_text/speech_to_text.dart';

import 'voice.dart';
import 'voice_screen.dart';

void main() {
  runApp(const SevaApp());
}

class SevaApp extends StatelessWidget {
  const SevaApp({super.key});

  @override
  Widget build(BuildContext context) {
    return const MaterialApp(
      debugShowCheckedModeBanner: false,
      home: VoiceHome(),
    );
  }
}

class VoiceHome extends StatefulWidget {
  const VoiceHome({super.key});

  @override
  State<VoiceHome> createState() => _VoiceHomeState();
}

class _VoiceHomeState extends State<VoiceHome> {
  final SpeechToText _speech = SpeechToText();
  final FlutterTts _tts = FlutterTts();
  final TextEditingController _baseUrl = TextEditingController(text: 'http://10.0.2.2:8000');
  final TextEditingController _token = TextEditingController();
  final TextEditingController _journeyId = TextEditingController();

  String _spoken = 'Mic dabao. Main server ki line hi bolunga.';
  String _heard = '';
  String _note = 'Awaaz is phone pe rehti hai. Server ko sirf shabd jaate hain.';
  bool _listening = false;

  @override
  void dispose() {
    _baseUrl.dispose();
    _token.dispose();
    _journeyId.dispose();
    super.dispose();
  }

  Future<void> _toggleMic() async {
    if (_listening) {
      await _speech.stop();
      setState(() => _listening = false);
      return;
    }
    final ready = await _speech.initialize();
    if (!ready) {
      setState(() {
        _note = 'Is phone pe speech recognition nahi chali. Awaaz server pe nahi bheji.';
      });
      return;
    }
    setState(() => _listening = true);
    await _speech.listen(
      onResult: (result) async {
        if (!result.finalResult) {
          setState(() => _heard = result.recognizedWords);
          return;
        }
        await _speech.stop();
        setState(() {
          _listening = false;
          _heard = result.recognizedWords;
        });
        await _send(result.recognizedWords);
      },
      listenOptions: SpeechListenOptions(
        onDevice: true,
        partialResults: true,
        listenMode: ListenMode.dictation,
        localeId: 'hi_IN',
        listenFor: const Duration(seconds: 20),
        pauseFor: const Duration(seconds: 3),
        cancelOnError: true,
      ),
    );
  }

  Future<void> _send(String transcript) async {
    final token = _token.text.trim();
    final journeyId = _journeyId.text.trim();
    if (token.isEmpty || journeyId.isEmpty) {
      setState(() {
        _note = 'Server se judne ke liye token aur journey chahiye. Main khud se jawab nahi banaunga.';
      });
      return;
    }
    try {
      final body = await _postHeard(
        baseUrl: _baseUrl.text.trim(),
        token: token,
        journeyId: journeyId,
        transcript: transcript,
      );
      final sentence = sentenceToSpeak(body);
      setState(() {
        _spoken = sentence;
        _note = 'Awaaz is phone pe rehti hai. Server ko sirf shabd jaate hain.';
      });
      await _tts.setLanguage('hi-IN');
      await _tts.speak(sentence);
    } catch (error) {
      setState(() => _note = 'Server ne jawab nahi diya. $error');
    }
  }

  Future<void> _openSetup() async {
    await showModalBottomSheet<void>(
      context: context,
      isScrollControlled: true,
      backgroundColor: const Color(0xFFF3EBDD),
      builder: (context) {
        return Padding(
          padding: EdgeInsets.fromLTRB(24, 20, 24, 24 + MediaQuery.viewInsetsOf(context).bottom),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              TextField(controller: _baseUrl, decoration: const InputDecoration(labelText: 'Server')),
              TextField(controller: _token, decoration: const InputDecoration(labelText: 'Token')),
              TextField(controller: _journeyId, decoration: const InputDecoration(labelText: 'Journey')),
            ],
          ),
        );
      },
    );
  }

  @override
  Widget build(BuildContext context) {
    return Stack(
      children: [
        VoiceScreen(
          spoken: _spoken,
          heard: _heard,
          note: _note,
          listening: _listening,
          onMic: _toggleMic,
        ),
        Positioned(
          top: 36,
          right: 12,
          child: IconButton(onPressed: _openSetup, icon: const Icon(Icons.tune_rounded)),
        ),
      ],
    );
  }
}

Future<Map<String, Object?>> _postHeard({
  required String baseUrl,
  required String token,
  required String journeyId,
  required String transcript,
}) async {
  final client = HttpClient();
  try {
    final request = await client.postUrl(
      Uri.parse('$baseUrl/api/v1/journeys/$journeyId/heard'),
    );
    request.headers.set(HttpHeaders.authorizationHeader, 'Bearer $token');
    request.headers.contentType = ContentType.json;
    request.write(jsonEncode(heardRequestBody(transcript)));
    final response = await request.close();
    final text = await response.transform(utf8.decoder).join();
    final decoded = jsonDecode(text);
    if (response.statusCode != 200 || decoded is! Map) {
      throw StateError('Server ne jawab nahi diya.');
    }
    return decoded.map((key, value) => MapEntry(key.toString(), value));
  } finally {
    client.close();
  }
}
