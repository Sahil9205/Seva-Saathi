import 'package:material_ui/material_ui.dart';

class VoiceScreen extends StatelessWidget {
  const VoiceScreen({
    super.key,
    required this.spoken,
    required this.heard,
    required this.note,
    required this.listening,
    required this.onMic,
  });

  final String spoken;
  final String heard;
  final String note;
  final bool listening;
  final VoidCallback onMic;

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      backgroundColor: const Color(0xFFF3EBDD),
      body: SafeArea(
        child: Padding(
          padding: const EdgeInsets.fromLTRB(28, 28, 28, 24),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              const Text(
                'SEVASAATHI',
                style: TextStyle(
                  color: Color(0xFF8A5A3B),
                  fontSize: 13,
                  letterSpacing: 2.4,
                  fontWeight: FontWeight.w700,
                ),
              ),
              const SizedBox(height: 28),
              const Text(
                'Server ki line',
                style: TextStyle(color: Color(0xFF5E6A64), fontSize: 16),
              ),
              const SizedBox(height: 10),
              Text(
                spoken,
                style: const TextStyle(
                  color: Color(0xFF1E332C),
                  fontSize: 32,
                  height: 1.25,
                  fontWeight: FontWeight.w600,
                ),
              ),
              const Spacer(),
              Text(
                heard.isEmpty ? 'Jo sunenge, yahin dikhega.' : heard,
                style: const TextStyle(color: Color(0xFF3E4A45), fontSize: 18, height: 1.4),
              ),
              const SizedBox(height: 18),
              Text(note, style: const TextStyle(color: Color(0xFF6E6256), fontSize: 14, height: 1.4)),
              const SizedBox(height: 28),
              Center(
                child: SizedBox(
                  width: 96,
                  height: 96,
                  child: FilledButton(
                    onPressed: onMic,
                    style: FilledButton.styleFrom(
                      backgroundColor: listening ? const Color(0xFFB55233) : const Color(0xFF1E332C),
                      shape: const CircleBorder(),
                    ),
                    child: Icon(listening ? Icons.stop_rounded : Icons.mic_rounded, size: 36),
                  ),
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}
