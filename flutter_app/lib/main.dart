import 'dart:convert';
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:flutter_tts/flutter_tts.dart';
import 'package:speech_to_text/speech_to_text.dart';

void main() => runApp(const ElaraApp());

class ElaraApp extends StatelessWidget {
  const ElaraApp({super.key});

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: 'ELARA',
      debugShowCheckedModeBanner: false,
      theme: ThemeData(
        colorScheme: ColorScheme.fromSeed(
          seedColor: const Color(0xff0f766e),
          brightness: Brightness.light,
        ),
        useMaterial3: true,
      ),
      home: const ChatPage(),
    );
  }
}

class ChatPage extends StatefulWidget {
  const ChatPage({super.key});

  @override
  State<ChatPage> createState() => _ChatPageState();
}

class _ChatPageState extends State<ChatPage> {
  final _input = TextEditingController();
  final _apiUrl = TextEditingController(text: 'http://10.0.2.2:8000');
  final _messages = <_Message>[];
  final _speech = SpeechToText();
  final _tts = FlutterTts();
  WebSocket? _liveSocket;
  String _liveReply = '';
  String _taskType = 'normal_chat';
  String _status = 'Not connected';
  String _ollamaStatus = 'Unknown';
  bool _sending = false;
  bool _listening = false;
  bool _liveSession = false;
  bool _micMuted = false;
  bool _speakerMuted = false;

  @override
  void initState() {
    super.initState();
    _loadConnection();
    _initializeVoice();
  }

  @override
  void dispose() {
    _input.dispose();
    _apiUrl.dispose();
    _speech.stop();
    _tts.stop();
    _liveSocket?.close();
    super.dispose();
  }

  Future<void> _send() async {
    final message = _input.text.trim();
    if (message.isEmpty || _sending) return;

    if (_liveSession && _liveSocket != null) {
      setState(() {
        _messages.add(_Message(message, true));
        _input.clear();
        _status = 'Live thinking...';
        _liveReply = '';
      });
      _liveSocket!.add(jsonEncode({'type': 'text', 'text': message}));
      return;
    }

    setState(() {
      _messages.add(_Message(message, true));
      _input.clear();
      _sending = true;
      _status = 'Thinking...';
    });

    final client = HttpClient();
    try {
      final request = await client.postUrl(
        Uri.parse('${_apiUrl.text.trim()}/chat'),
      );
      request.headers.contentType = ContentType.json;
      request.write(jsonEncode({'message': message, 'task_type': _taskType}));
      final response = await request.close();
      final body = await response.transform(utf8.decoder).join();
      if (response.statusCode < 200 || response.statusCode >= 300) {
        throw HttpException('Server returned ${response.statusCode}');
      }
      final data = jsonDecode(body) as Map<String, dynamic>;
      if (!mounted) return;
      setState(() {
        _messages.add(
          _Message(data['content'] as String? ?? 'Empty response', false),
        );
        _status = 'Connected via ${data['provider'] ?? 'unknown'}';
      });
      if (_taskType == 'voice_chat' && !_speakerMuted) {
        await _tts.setLanguage('en-US');
        await _tts.speak(data['content'] as String? ?? '');
      }
    } catch (error) {
      if (!mounted) return;
      setState(() {
        _messages.add(
          _Message('Connection failed: $error', false, error: true),
        );
        _status = 'Connection error';
      });
    } finally {
      client.close();
      if (mounted) setState(() => _sending = false);
    }
  }

  Future<void> _initializeVoice() async {
    await _tts.setSpeechRate(0.46);
    await _tts.setPitch(1.0);
    final available = await _speech.initialize(
      onStatus: (status) {
        if (!mounted) return;
        setState(() => _listening = status == 'listening');
      },
      onError: (_) {
        if (!mounted) return;
        setState(() {
          _listening = false;
          _status = 'Microphone unavailable';
        });
      },
    );
    if (!available && mounted) {
      setState(() => _status = 'Microphone unavailable');
    }
  }

  Future<void> _toggleVoice() async {
    if (_sending || _micMuted) return;
    if (_listening) {
      await _speech.stop();
      if (mounted) setState(() => _listening = false);
      return;
    }

    final available = await _speech.initialize();
    if (!available) {
      if (mounted) setState(() => _status = 'Microphone permission required');
      return;
    }

    setState(() {
      _taskType = 'voice_chat';
      _listening = true;
      _status = 'Listening...';
      _input.clear();
    });
    await _speech.listen(
      listenOptions: SpeechListenOptions(
        localeId: 'ur_PK',
        partialResults: true,
      ),
      onResult: (result) {
        if (!mounted) return;
        setState(() => _input.text = result.recognizedWords);
        if (result.finalResult) {
          _speech.stop();
          setState(() => _listening = false);
          _send();
        }
      },
    );
  }

  Future<void> _toggleMicMute() async {
    if (_listening) await _speech.stop();
    if (mounted) {
      setState(() {
        _micMuted = !_micMuted;
        _listening = false;
        _liveSession = true;
        _status = _micMuted ? 'Mic muted' : 'Standby - say Hey Elara';
      });
    }
  }

  Future<void> _toggleSpeakerMute() async {
    if (!_speakerMuted) await _tts.stop();
    if (mounted) setState(() => _speakerMuted = !_speakerMuted);
  }

  void _toggleLiveSession() {
    if (_liveSession) {
      _speech.stop();
      _tts.stop();
      _liveSocket?.add(jsonEncode({'type': 'end'}));
      _liveSocket?.close();
      _liveSocket = null;
    } else {
      _connectLive();
    }
    setState(() {
      _liveSession = !_liveSession;
      _micMuted = false;
      _listening = false;
      _status = _liveSession ? 'Standby - say Hey Elara' : 'Idle';
    });
  }

  Future<void> _connectLive() async {
    try {
      final baseUrl = _apiUrl.text.trim().replaceAll(RegExp(r'/+$'), '');
      final websocketUrl = baseUrl
          .replaceFirst('https://', 'wss://')
          .replaceFirst('http://', 'ws://');
      final socket = await WebSocket.connect('$websocketUrl/ws/live');
      if (!mounted) {
        socket.close();
        return;
      }
      _liveSocket = socket;
      socket.listen(
        (event) {
          if (event is! String) return;
          final data = jsonDecode(event) as Map<String, dynamic>;
          final type = data['type'];
          if (!mounted) return;
          if (type == 'session_ready') {
            setState(() => _status = 'Live connected via Gemini');
          } else if (type == 'text_delta') {
            setState(() {
              _liveReply += data['text'] as String? ?? '';
              _status = 'Live speaking...';
            });
          } else if (type == 'turn_complete') {
            final reply = _liveReply.trim();
            if (reply.isNotEmpty) {
              setState(() => _messages.add(_Message(reply, false)));
              if (!_speakerMuted) {
                _tts.setLanguage('en-US');
                _tts.speak(reply);
              }
            }
            setState(() => _status = 'Live connected via Gemini');
          } else if (type == 'error') {
            setState(() => _status = 'Live unavailable - use fallback');
            _liveSocket?.close();
            _liveSocket = null;
          }
        },
        onError: (_) {
          if (!mounted) return;
          setState(() {
            _status = 'Live unavailable - use fallback';
            _liveSocket = null;
          });
        },
        onDone: () {
          if (mounted && _liveSession) {
            setState(() {
              _status = 'Live disconnected';
              _liveSocket = null;
            });
          }
        },
      );
    } catch (_) {
      if (!mounted) return;
      setState(() => _status = 'Live unavailable - use fallback');
    }
  }

  Widget _buildLiveConsole(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    final state = _listening
        ? 'Listening'
        : _sending
        ? 'Speaking soon'
        : _micMuted
        ? 'Mic muted'
        : _liveSession
        ? 'Standby'
        : 'Idle';
    final stateColor = _listening ? scheme.primary : scheme.onSurfaceVariant;

    return Container(
      margin: const EdgeInsets.fromLTRB(16, 14, 16, 8),
      padding: const EdgeInsets.all(18),
      decoration: BoxDecoration(
        color: scheme.inverseSurface,
        borderRadius: BorderRadius.circular(24),
      ),
      child: Column(
        children: [
          Row(
            children: [
              Icon(Icons.graphic_eq, color: scheme.inversePrimary),
              const SizedBox(width: 10),
              Text(
                'LIVE CONSOLE',
                style: Theme.of(context).textTheme.labelLarge?.copyWith(
                  color: scheme.inversePrimary,
                  letterSpacing: 1.4,
                ),
              ),
              const Spacer(),
              Text(state, style: TextStyle(color: stateColor)),
            ],
          ),
          const SizedBox(height: 18),
          Container(
            width: 116,
            height: 116,
            decoration: BoxDecoration(
              shape: BoxShape.circle,
              color: _listening ? scheme.primary : scheme.inversePrimary,
              boxShadow: [
                BoxShadow(
                  color: (_listening ? scheme.primary : scheme.inversePrimary)
                      .withValues(alpha: 0.35),
                  blurRadius: 28,
                  spreadRadius: 8,
                ),
              ],
            ),
            child: Icon(
              _listening ? Icons.mic : Icons.auto_awesome,
              size: 44,
              color: scheme.inverseSurface,
            ),
          ),
          const SizedBox(height: 14),
          Text(
            'Hey Elara',
            style: Theme.of(context).textTheme.titleMedium?.copyWith(
              color: scheme.onInverseSurface,
              fontWeight: FontWeight.w600,
            ),
          ),
          const SizedBox(height: 4),
          Text(
            _liveSession
                ? 'Ready for your Roman Urdu command'
                : 'Live session is off',
            style: TextStyle(
              color: scheme.onInverseSurface.withValues(alpha: 0.7),
            ),
          ),
          const SizedBox(height: 16),
          Row(
            mainAxisAlignment: MainAxisAlignment.center,
            children: [
              IconButton(
                onPressed: _liveSession ? _toggleMicMute : null,
                tooltip: _micMuted ? 'Unmute microphone' : 'Mute microphone',
                icon: Icon(_micMuted ? Icons.mic_off : Icons.mic),
                color: _micMuted ? scheme.error : scheme.onInverseSurface,
              ),
              const SizedBox(width: 8),
              FilledButton.icon(
                onPressed: _toggleLiveSession,
                icon: Icon(_liveSession ? Icons.stop : Icons.play_arrow),
                label: Text(_liveSession ? 'End session' : 'Start live'),
              ),
              const SizedBox(width: 8),
              IconButton(
                onPressed: _toggleSpeakerMute,
                tooltip: _speakerMuted ? 'Unmute speaker' : 'Mute speaker',
                icon: Icon(_speakerMuted ? Icons.volume_off : Icons.volume_up),
                color: _speakerMuted ? scheme.error : scheme.onInverseSurface,
              ),
            ],
          ),
        ],
      ),
    );
  }

  Future<void> _loadConnection() async {
    final preferences = await SharedPreferences.getInstance();
    final savedUrl = preferences.getString('elara_api_url');
    if (!mounted) return;
    if (savedUrl != null && savedUrl.isNotEmpty) {
      _apiUrl.text = savedUrl;
    }
    await _checkStatus();
  }

  Future<void> _checkStatus() async {
    final client = HttpClient();
    try {
      final request = await client.getUrl(
        Uri.parse(
          '${_apiUrl.text.trim().replaceAll(RegExp(r'/+$'), '')}/status',
        ),
      );
      final response = await request.close();
      final body = await response.transform(utf8.decoder).join();
      if (response.statusCode < 200 || response.statusCode >= 300) {
        throw HttpException('Server returned ${response.statusCode}');
      }
      final data = jsonDecode(body) as Map<String, dynamic>;
      if (!mounted) return;
      setState(() {
        _status = 'Elara ${data['status'] ?? 'unknown'}';
        _ollamaStatus = 'Ollama ${data['ollama'] ?? 'unknown'}';
      });
    } catch (_) {
      if (!mounted) return;
      setState(() {
        _status = 'Elara offline';
        _ollamaStatus = 'Ollama unknown';
      });
    } finally {
      client.close();
    }
  }

  void _settings() {
    showModalBottomSheet<void>(
      context: context,
      isScrollControlled: true,
      builder: (context) => Padding(
        padding: EdgeInsets.fromLTRB(
          24,
          20,
          24,
          MediaQuery.viewInsetsOf(context).bottom + 24,
        ),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              'Backend connection',
              style: Theme.of(context).textTheme.titleLarge,
            ),
            const SizedBox(height: 16),
            TextField(
              controller: _apiUrl,
              keyboardType: TextInputType.url,
              decoration: const InputDecoration(
                labelText: 'ELARA API URL',
                hintText: 'http://192.168.1.10:8000',
                border: OutlineInputBorder(),
              ),
            ),
            const SizedBox(height: 16),
            FilledButton.icon(
              onPressed: () async {
                final preferences = await SharedPreferences.getInstance();
                await preferences.setString(
                  'elara_api_url',
                  _apiUrl.text.trim().replaceAll(RegExp(r'/+$'), ''),
                );
                if (!context.mounted) return;
                Navigator.pop(context);
                _checkStatus();
              },
              icon: const Icon(Icons.check),
              label: const Text('Save connection'),
            ),
          ],
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(
        title: const Row(
          children: [
            Icon(Icons.auto_awesome),
            SizedBox(width: 10),
            Text('ELARA'),
          ],
        ),
        actions: [
          IconButton(
            onPressed: _settings,
            tooltip: 'Connection settings',
            icon: const Icon(Icons.settings_outlined),
          ),
          const SizedBox(width: 8),
        ],
      ),
      body: Column(
        children: [
          Container(
            width: double.infinity,
            color: Theme.of(context).colorScheme.surfaceContainerHighest,
            padding: const EdgeInsets.symmetric(horizontal: 20, vertical: 10),
            child: Row(
              children: [
                Icon(
                  Icons.circle,
                  size: 10,
                  color: _status == 'Connection error'
                      ? Colors.red
                      : Colors.teal,
                ),
                const SizedBox(width: 8),
                Text(_status, style: Theme.of(context).textTheme.labelMedium),
                const SizedBox(width: 16),
                Text(
                  _ollamaStatus,
                  style: Theme.of(context).textTheme.labelMedium,
                ),
              ],
            ),
          ),
          Expanded(
            child: Column(
              children: [
                _buildLiveConsole(context),
                Expanded(
                  child: _messages.isEmpty
                      ? Center(
                          child: Text(
                            'Ready when you are',
                            style: Theme.of(context).textTheme.headlineSmall,
                          ),
                        )
                      : ListView.builder(
                          padding: const EdgeInsets.all(16),
                          itemCount: _messages.length,
                          itemBuilder: (context, index) =>
                              _Bubble(message: _messages[index]),
                        ),
                ),
              ],
            ),
          ),
          SafeArea(
            child: Padding(
              padding: const EdgeInsets.fromLTRB(16, 8, 16, 16),
              child: Row(
                crossAxisAlignment: CrossAxisAlignment.end,
                children: [
                  IconButton(
                    onPressed: _sending ? null : _toggleVoice,
                    tooltip: _listening ? 'Stop listening' : 'Speak to ELARA',
                    icon: Icon(_listening ? Icons.mic : Icons.mic_none),
                    color: _listening
                        ? Theme.of(context).colorScheme.error
                        : null,
                  ),
                  Expanded(
                    child: TextField(
                      controller: _input,
                      minLines: 1,
                      maxLines: 4,
                      decoration: InputDecoration(
                        hintText: 'Message ELARA',
                        prefixIcon: DropdownButtonHideUnderline(
                          child: DropdownButton<String>(
                            value: _taskType,
                            padding: const EdgeInsets.only(left: 12),
                            items: const [
                              DropdownMenuItem(
                                value: 'normal_chat',
                                child: Text('Chat'),
                              ),
                              DropdownMenuItem(
                                value: 'voice_chat',
                                child: Text('Voice'),
                              ),
                              DropdownMenuItem(
                                value: 'private_task',
                                child: Text('Private'),
                              ),
                              DropdownMenuItem(
                                value: 'developer_task',
                                child: Text('Dev'),
                              ),
                            ],
                            onChanged: (value) => setState(
                              () => _taskType = value ?? 'normal_chat',
                            ),
                          ),
                        ),
                        border: OutlineInputBorder(
                          borderRadius: BorderRadius.circular(18),
                        ),
                      ),
                      onSubmitted: (_) => _send(),
                    ),
                  ),
                  const SizedBox(width: 8),
                  IconButton.filled(
                    onPressed: _sending ? null : _send,
                    tooltip: 'Send message',
                    icon: _sending
                        ? const SizedBox(
                            width: 20,
                            height: 20,
                            child: CircularProgressIndicator(strokeWidth: 2),
                          )
                        : const Icon(Icons.arrow_upward),
                  ),
                ],
              ),
            ),
          ),
        ],
      ),
    );
  }
}

class _Message {
  const _Message(this.text, this.user, {this.error = false});

  final String text;
  final bool user;
  final bool error;
}

class _Bubble extends StatelessWidget {
  const _Bubble({required this.message});

  final _Message message;

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    return Align(
      alignment: message.user ? Alignment.centerRight : Alignment.centerLeft,
      child: Container(
        constraints: const BoxConstraints(maxWidth: 420),
        margin: const EdgeInsets.only(bottom: 12),
        padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 12),
        decoration: BoxDecoration(
          color: message.error
              ? scheme.errorContainer
              : message.user
              ? scheme.primaryContainer
              : scheme.surfaceContainerHighest,
          borderRadius: BorderRadius.circular(16),
        ),
        child: Text(message.text),
      ),
    );
  }
}
