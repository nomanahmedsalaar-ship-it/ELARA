import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

import 'package:flutter/material.dart';
import 'package:flutter_sound/flutter_sound.dart';
import 'package:flutter_tts/flutter_tts.dart';
import 'package:record/record.dart';
import 'package:speech_to_text/speech_to_text.dart';

class LivePage extends StatefulWidget {
  const LivePage({required this.apiUrl, super.key});

  final String apiUrl;

  @override
  State<LivePage> createState() => _LivePageState();
}

class _LivePageState extends State<LivePage> {
  final _input = TextEditingController();
  final _recorder = AudioRecorder();
  final _player = FlutterSoundPlayer();
  final _tts = FlutterTts();
  final _speech = SpeechToText();
  final _transcript = <String>[];

  WebSocket? _socket;
  StreamSubscription<Uint8List>? _audioSubscription;
  String _reply = '';
  String _state = 'Idle';
  bool _connected = false;
  bool _micMuted = false;
  bool _speakerMuted = false;
  bool _fallback = false;
  bool _fallbackListening = false;

  @override
  void dispose() {
    _input.dispose();
    _audioSubscription?.cancel();
    _recorder.dispose();
    _player.closePlayer();
    _tts.stop();
    _speech.stop();
    _socket?.close();
    super.dispose();
  }

  Future<void> _startSession() async {
    if (_connected) return;
    setState(() {
      _state = 'Connecting';
      _fallback = false;
      _reply = '';
    });

    try {
      final baseUrl = widget.apiUrl.trim().replaceAll(RegExp(r'/+$'), '');
      final websocketUrl = baseUrl
          .replaceFirst('https://', 'wss://')
          .replaceFirst('http://', 'ws://');
      final socket = await WebSocket.connect('$websocketUrl/ws/live');
      await _player.openPlayer();
      await _player.startPlayerFromStream(
        codec: Codec.pcm16,
        numChannels: 1,
        sampleRate: 24000,
        bufferSize: 4096,
        interleaved: true,
      );
      _socket = socket;
      _connected = true;
      socket.listen(
        _handleServerMessage,
        onError: _handleDisconnect,
        onDone: _handleDisconnect,
      );
      if (mounted) setState(() => _state = 'Live - Gemini');
    } catch (_) {
      if (mounted) {
        setState(() {
          _fallback = true;
          _state = 'Ollama fallback';
        });
      }
    }
  }

  Future<void> _toggleMic() async {
    if (_fallback) {
      await _toggleFallbackMic();
      return;
    }
    if (!_connected) {
      await _startSession();
      if (!_connected) return;
    }
    if (_micMuted) {
      setState(() => _micMuted = false);
      await _startRecorder();
      return;
    }
    if (_audioSubscription != null) {
      await _audioSubscription?.cancel();
      _audioSubscription = null;
      await _recorder.stop();
      if (mounted) {
        setState(() {
          _micMuted = true;
          _state = 'Mic muted';
        });
      }
      return;
    }
    await _startRecorder();
  }

  Future<void> _toggleFallbackMic() async {
    if (_micMuted) {
      setState(() => _micMuted = false);
    }
    if (_fallbackListening) {
      await _speech.stop();
      if (mounted) {
        setState(() {
          _fallbackListening = false;
          _micMuted = true;
          _state = 'Mic muted';
        });
      }
      return;
    }
    final available = await _speech.initialize();
    if (!available) {
      if (mounted) setState(() => _state = 'Microphone permission required');
      return;
    }
    if (mounted) {
      setState(() {
        _fallbackListening = true;
        _micMuted = false;
        _state = 'Listening for fallback';
      });
    }
    await _speech.listen(
      listenOptions: SpeechListenOptions(
        localeId: 'ur_PK',
        partialResults: true,
      ),
      onResult: (result) {
        if (!mounted) return;
        _input.text = result.recognizedWords;
        if (result.finalResult) {
          _speech.stop();
          _fallbackListening = false;
          _sendFallback();
        }
      },
    );
  }

  Future<void> _startRecorder() async {
    final allowed = await _recorder.hasPermission();
    if (!allowed) {
      if (mounted) setState(() => _state = 'Microphone permission required');
      return;
    }
    final stream = await _recorder.startStream(
      const RecordConfig(
        encoder: AudioEncoder.pcm16bits,
        sampleRate: 16000,
        numChannels: 1,
      ),
    );
    _audioSubscription = stream.listen((chunk) {
      if (_connected && !_micMuted) {
        _socket?.add(
          jsonEncode({
            'type': 'audio',
            'mime_type': 'audio/pcm;rate=16000',
            'data': base64Encode(chunk),
          }),
        );
      }
    });
    if (mounted) {
      setState(() {
        _micMuted = false;
        _state = 'Listening';
      });
    }
  }

  void _handleServerMessage(dynamic event) {
    if (event is! String) return;
    final data = jsonDecode(event) as Map<String, dynamic>;
    if (!mounted) return;
    switch (data['type']) {
      case 'session_ready':
        setState(() {
          _connected = true;
          _state = 'Live - Gemini';
        });
      case 'audio':
        if (!_speakerMuted) {
          final bytes = base64Decode(data['data'] as String);
          _player.uint8ListSink?.add(Uint8List.fromList(bytes));
          setState(() => _state = 'Speaking');
        }
      case 'text_delta':
        setState(() => _reply += data['text'] as String? ?? '');
      case 'turn_complete':
        if (_reply.trim().isNotEmpty) {
          setState(() => _transcript.add(_reply.trim()));
          _reply = '';
        }
        setState(() => _state = 'Live - Gemini');
      case 'error':
        _switchToFallback(
          data['message'] as String? ?? 'Gemini Live unavailable',
        );
    }
  }

  void _handleDisconnect([Object? error]) {
    if (!mounted) return;
    _connected = false;
    _socket = null;
    _switchToFallback('Gemini Live unavailable');
  }

  void _switchToFallback(String reason) {
    _audioSubscription?.cancel();
    _audioSubscription = null;
    _recorder.stop();
    setState(() {
      _connected = false;
      _fallback = true;
      _state = 'Ollama fallback: $reason';
    });
  }

  Future<void> _sendFallback() async {
    final text = _input.text.trim();
    if (text.isEmpty) return;
    setState(() {
      _transcript.add('You: $text');
      _input.clear();
      _state = 'Ollama thinking';
    });
    final client = HttpClient();
    try {
      final request = await client.postUrl(Uri.parse('${widget.apiUrl}/chat'));
      request.headers.contentType = ContentType.json;
      request.write(jsonEncode({'message': text, 'task_type': 'voice_chat'}));
      final response = await request.close();
      final body = await response.transform(utf8.decoder).join();
      final data = jsonDecode(body) as Map<String, dynamic>;
      final content = data['content'] as String? ?? 'Empty response';
      if (!mounted) return;
      setState(() {
        _transcript.add(content);
        _state = 'Ollama + TTS';
      });
      if (!_speakerMuted) {
        await _tts.setLanguage('en-US');
        await _tts.speak(content);
      }
    } catch (_) {
      if (mounted) setState(() => _state = 'Ollama unavailable');
    } finally {
      client.close();
    }
  }

  Future<void> _endSession() async {
    await _speech.stop();
    _fallbackListening = false;
    await _audioSubscription?.cancel();
    _audioSubscription = null;
    await _recorder.stop();
    _socket?.add(jsonEncode({'type': 'end'}));
    await _socket?.close();
    _socket = null;
    if (mounted) {
      setState(() {
        _connected = false;
        _micMuted = false;
        _state = 'Idle';
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    return Scaffold(
      appBar: AppBar(
        title: const Text('ELARA Live Voice'),
        actions: [
          IconButton(
            onPressed: _speakerMuted
                ? () => setState(() => _speakerMuted = false)
                : () async {
                    await _tts.stop();
                    if (mounted) setState(() => _speakerMuted = true);
                  },
            tooltip: _speakerMuted ? 'Unmute speaker' : 'Mute speaker',
            icon: Icon(_speakerMuted ? Icons.volume_off : Icons.volume_up),
          ),
        ],
      ),
      body: Padding(
        padding: const EdgeInsets.all(20),
        child: Column(
          children: [
            Text(
              'Hey Elara',
              style: Theme.of(context).textTheme.headlineMedium,
            ),
            const SizedBox(height: 8),
            Text(
              _state,
              style: Theme.of(
                context,
              ).textTheme.titleMedium?.copyWith(color: scheme.primary),
            ),
            const SizedBox(height: 24),
            Expanded(
              child: ListView.builder(
                itemCount: _transcript.length + (_reply.isEmpty ? 0 : 1),
                itemBuilder: (context, index) {
                  final text = index < _transcript.length
                      ? _transcript[index]
                      : _reply;
                  return Padding(
                    padding: const EdgeInsets.only(bottom: 12),
                    child: Text(text),
                  );
                },
              ),
            ),
            if (_fallback)
              TextField(
                controller: _input,
                decoration: const InputDecoration(
                  hintText: 'Fallback text command',
                  border: OutlineInputBorder(),
                ),
                onSubmitted: (_) => _sendFallback(),
              ),
            const SizedBox(height: 16),
            Row(
              mainAxisAlignment: MainAxisAlignment.center,
              children: [
                IconButton.filled(
                  onPressed: _toggleMic,
                  tooltip: _micMuted ? 'Unmute microphone' : 'Mute microphone',
                  icon: Icon(_micMuted ? Icons.mic_off : Icons.mic),
                ),
                const SizedBox(width: 20),
                FilledButton.icon(
                  onPressed: _connected ? _endSession : _startSession,
                  icon: Icon(_connected ? Icons.stop : Icons.play_arrow),
                  label: Text(_connected ? 'End session' : 'Start live'),
                ),
                if (_fallback) ...[
                  const SizedBox(width: 12),
                  IconButton.filledTonal(
                    onPressed: _sendFallback,
                    tooltip: 'Send fallback command',
                    icon: const Icon(Icons.send),
                  ),
                ],
              ],
            ),
          ],
        ),
      ),
    );
  }
}
