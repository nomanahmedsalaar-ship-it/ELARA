import 'dart:async';
import 'dart:convert';
import 'dart:typed_data';

import 'package:flutter/material.dart';
import 'package:flutter_pcm_sound/flutter_pcm_sound.dart';
import 'package:flutter_tts/flutter_tts.dart';
import 'package:http/http.dart' as http;
import 'package:web_socket_channel/web_socket_channel.dart';

const String elaraServer = 'http://192.168.1.3:8001';
const String elaraLiveServer = 'ws://192.168.1.3:8001/ws/live';

void main() {
  runApp(const ElaraApp());
}

class ElaraApp extends StatelessWidget {
  const ElaraApp({super.key});
  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      debugShowCheckedModeBanner: false,
      title: 'ELARA',
      theme: ThemeData(
        brightness: Brightness.dark,
        scaffoldBackgroundColor: const Color(0xFF05070D),
        colorScheme: ColorScheme.fromSeed(
          seedColor: const Color(0xFF00B7FF),
          brightness: Brightness.dark,
        ),
        useMaterial3: true,
      ),
      home: const ElaraChatScreen(),
    );
  }
}

class ElaraChatScreen extends StatefulWidget {
  const ElaraChatScreen({super.key});

  @override
  State<ElaraChatScreen> createState() => _ElaraChatScreenState();
}

class _ElaraChatScreenState extends State<ElaraChatScreen> {
  final TextEditingController _controller = TextEditingController();
  final ScrollController _scrollController = ScrollController();
  final FlutterTts _tts = FlutterTts();

  WebSocketChannel? _liveChannel;
  StreamSubscription? _liveSubscription;

  final List<_ChatMessage> _messages = [
    const _ChatMessage(
      text: 'Assalam-o-Alaikum. Main ELARA hoon. Aap kaise madad chahte hain?',
      isUser: false,
    ),
  ];

  bool _sending = false;
  bool _liveReady = false;
  bool _pcmReady = false;
  String _provider = 'Connecting...';
  String _serverStatus = 'Checking...';
  String _liveText = '';

  @override
  void initState() {
    super.initState();
    _configureTts();
    _setupGeminiAudio();
    _checkServer();
  }

  Future<void> _configureTts() async {
    await _tts.setLanguage('en-US');
    await _tts.setSpeechRate(0.45);
    await _tts.setPitch(0.95);
    await _tts.setVolume(1.0);
  }

  Future<void> _setupGeminiAudio() async {
    try {
      await FlutterPcmSound.setup(sampleRate: 24000, channelCount: 1);

      await FlutterPcmSound.setFeedThreshold(4800);

      _pcmReady = true;
      FlutterPcmSound.start();
    } catch (_) {
      _pcmReady = false;
    }
  }

  @override
  void dispose() {
    _liveSubscription?.cancel();
    _liveChannel?.sink.close();
    _tts.stop();
    FlutterPcmSound.release();
    _controller.dispose();
    _scrollController.dispose();
    super.dispose();
  }

  Future<void> _checkServer() async {
    try {
      final response = await http
          .get(Uri.parse('$elaraServer/status'))
          .timeout(const Duration(seconds: 5));

      if (!mounted) return;

      if (response.statusCode == 200) {
        final data = jsonDecode(response.body) as Map<String, dynamic>;

        setState(() {
          _serverStatus = 'Online';
          _provider = '${data['provider']} â€¢ ${data['model']}';
        });
      } else {
        setState(() {
          _serverStatus = 'Offline';
          _provider = 'Unavailable';
        });
      }
    } catch (_) {
      if (!mounted) return;

      setState(() {
        _serverStatus = 'Offline';
        _provider = 'Unavailable';
      });
    }
  }

  Future<bool> _connectLive() async {
    if (_liveReady && _liveChannel != null) {
      return true;
    }

    debugPrint('[ELARA LIVE] Connecting to $elaraLiveServer');

    try {
      final channel = WebSocketChannel.connect(Uri.parse(elaraLiveServer));

      final ready = Completer<bool>();

      _liveSubscription = channel.stream.listen(
        (rawMessage) {
          try {
            final data =
                jsonDecode(rawMessage as String) as Map<String, dynamic>;

            final type = data['type']?.toString();

            if (type == 'session_ready') {
              _liveReady = true;

              if (!ready.isCompleted) {
                ready.complete(true);
              }

              if (mounted) {
                setState(() {
                  _provider = 'gemini_live';
                  _serverStatus = 'Online';
                });
              }
            } else if (type == 'audio') {
              debugPrint('[ELARA LIVE] AUDIO chunk received');
              _handleLiveAudio(data);
            } else if (type == 'text_delta') {
              final text = data['text']?.toString() ?? '';

              if (text.isNotEmpty && mounted) {
                setState(() {
                  _liveText += text;
                });
              }
            } else if (type == 'turn_complete') {
              _finishLiveTurn();
            } else if (type == 'error') {
              final code = data['code']?.toString() ?? 'UNKNOWN';
              final message = data['message']?.toString() ?? 'Unknown Live error';

              debugPrint('[ELARA LIVE] SERVER ERROR: $code - $message');

              if (mounted) {
                setState(() {
                  _provider = 'LIVE ERROR: $code';
                  _serverStatus = 'Online';
                });
              }

              if (!ready.isCompleted) {
                ready.complete(false);
              }

              _liveReady = false;
            }
          } catch (_) {
            if (!ready.isCompleted) {
              ready.complete(false);
            }
          }
        },
        onError: (error) {
          debugPrint('[ELARA LIVE] WEBSOCKET ERROR: $error');

          _liveReady = false;

          if (!ready.isCompleted) {
            ready.complete(false);
          }
        },
        onDone: () {
          debugPrint('[ELARA LIVE] WebSocket closed');

          _liveReady = false;

          if (!ready.isCompleted) {
            ready.complete(false);
          }
        },
      );

      _liveChannel = channel;

      final connected = await ready.future.timeout(
        const Duration(seconds: 8),
        onTimeout: () => false,
      );

      debugPrint('[ELARA LIVE] Connection result: $connected');

      if (!connected) {
        await _closeLive();
      }

      return connected;
    } catch (error, stackTrace) {
      debugPrint('[ELARA LIVE] CONNECTION EXCEPTION: $error');
      debugPrint('$stackTrace');

      await _closeLive();
      return false;
    }
  }

  Future<void> _closeLive() async {
    _liveReady = false;

    await _liveSubscription?.cancel();
    _liveSubscription = null;

    await _liveChannel?.sink.close();
    _liveChannel = null;
  }

  Future<void> _handleLiveAudio(Map<String, dynamic> data) async {
    final encoded = data['data']?.toString();

    if (encoded == null || encoded.isEmpty) return;

    if (!_pcmReady) return;

    try {
      final bytes = base64Decode(encoded);
      final samples = _bytesToInt16(bytes);

      debugPrint('[GEMINI AUDIO] bytes= samples= pcmReady=');

      if (samples.isEmpty) return;

      await FlutterPcmSound.feed(PcmArrayInt16.fromList(samples));
    } catch (_) {
      // Ignore individual audio chunk failures.
    }
  }

  void _finishLiveTurn() {
    if (!mounted) return;

    final text = _liveText.trim();

    if (text.isNotEmpty) {
      setState(() {
        _messages.add(_ChatMessage(text: text, isUser: false));
      });
    }

    _liveText = '';
    _sending = false;
    _scrollToBottom();
  }

  Future<void> _sendMessage() async {
    final message = _controller.text.trim();

    if (message.isEmpty || _sending) return;

    _controller.clear();

    setState(() {
      _messages.add(_ChatMessage(text: message, isUser: true));
      _sending = true;
      _liveText = '';
    });

    _scrollToBottom();

    final liveConnected = await _connectLive();

    if (liveConnected && _liveChannel != null) {
      try {
        _liveChannel!.sink.add(jsonEncode({'type': 'text', 'text': message}));

        return;
      } catch (_) {
        await _closeLive();
      }
    }

    await _sendOllamaFallback(message);
  }

  Future<void> _sendOllamaFallback(String message) async {
    try {
      final response = await http
          .post(
            Uri.parse('$elaraServer/chat'),
            headers: {'Content-Type': 'application/json'},
            body: jsonEncode({'message': message, 'task_type': 'normal_chat'}),
          )
          .timeout(const Duration(seconds: 60));

      if (!mounted) return;

      if (response.statusCode == 200) {
        final data = jsonDecode(response.body) as Map<String, dynamic>;

        final content = data['content']?.toString() ?? 'No response received.';
        final provider = data['provider']?.toString() ?? 'ollama';

        setState(() {
          _messages.add(_ChatMessage(text: content, isUser: false));

          _provider = provider;
          _serverStatus = 'Online';
          _sending = false;
        });

        if (provider.toLowerCase() == 'ollama') {
          await _speakOllamaResponse(content);
        }

        _scrollToBottom();
      } else {
        _showError('Server ne request accept nahi ki. Dobara try karein.');
      }
    } catch (_) {
      _showError('ELARA server se connection nahi ho saka.');
    }
  }

  Future<void> _speakOllamaResponse(String text) async {
    try {
      await _tts.stop();
      await _tts.speak(text);
    } catch (_) {
      // TTS failure should not break chat.
    }
  }

  void _showError(String message) {
    if (!mounted) return;

    setState(() {
      _messages.add(_ChatMessage(text: message, isUser: false, isError: true));
      _sending = false;
      _serverStatus = 'Offline';
    });

    _scrollToBottom();
  }

  void _scrollToBottom() {
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!_scrollController.hasClients) return;

      _scrollController.animateTo(
        _scrollController.position.maxScrollExtent,
        duration: const Duration(milliseconds: 250),
        curve: Curves.easeOut,
      );
    });
  }

  List<int> _bytesToInt16(List<int> bytes) {
    final samples = <int>[];

    for (var i = 0; i + 1 < bytes.length; i += 2) {
      var sample = bytes[i] | (bytes[i + 1] << 8);

      if ((sample & 0x8000) != 0) {
        sample -= 0x10000;
      }

      samples.add(sample);
    }

    return samples;
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(
        backgroundColor: const Color(0xFF080B13),
        elevation: 0,
        titleSpacing: 18,
        title: Row(
          children: [
            Container(
              width: 42,
              height: 42,
              decoration: BoxDecoration(
                shape: BoxShape.circle,
                border: Border.all(color: const Color(0xFF00B7FF), width: 1.5),
                boxShadow: const [
                  BoxShadow(color: Color(0x4400B7FF), blurRadius: 16),
                ],
              ),
              child: const Icon(Icons.auto_awesome, color: Color(0xFF00B7FF)),
            ),
            const SizedBox(width: 12),
            const Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  'ELARA',
                  style: TextStyle(
                    fontWeight: FontWeight.bold,
                    letterSpacing: 2,
                    fontSize: 18,
                  ),
                ),
                Text(
                  'Personal AI',
                  style: TextStyle(fontSize: 11, color: Colors.white54),
                ),
              ],
            ),
          ],
        ),
        actions: [
          Padding(
            padding: const EdgeInsets.only(right: 16),
            child: Center(
              child: Row(
                children: [
                  Container(
                    width: 8,
                    height: 8,
                    decoration: BoxDecoration(
                      shape: BoxShape.circle,
                      color: _serverStatus == 'Online'
                          ? Colors.greenAccent
                          : Colors.redAccent,
                    ),
                  ),
                  const SizedBox(width: 6),
                  Text(
                    _serverStatus,
                    style: const TextStyle(fontSize: 11, color: Colors.white60),
                  ),
                ],
              ),
            ),
          ),
        ],
      ),
      body: SafeArea(
        child: Column(
          children: [
            _buildProviderBar(),
            Expanded(
              child: ListView.builder(
                controller: _scrollController,
                padding: const EdgeInsets.fromLTRB(14, 16, 14, 16),
                itemCount: _messages.length,
                itemBuilder: (context, index) {
                  return _buildMessage(_messages[index]);
                },
              ),
            ),
            if (_sending)
              const Padding(
                padding: EdgeInsets.only(left: 20, bottom: 8),
                child: Align(
                  alignment: Alignment.centerLeft,
                  child: Text(
                    'ELARA is speaking...',
                    style: TextStyle(color: Colors.white54, fontSize: 12),
                  ),
                ),
              ),
            _buildInputBar(),
          ],
        ),
      ),
    );
  }

  Widget _buildProviderBar() {
    return Container(
      width: double.infinity,
      margin: const EdgeInsets.fromLTRB(14, 10, 14, 0),
      padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 9),
      decoration: BoxDecoration(
        color: const Color(0xFF0B101A),
        borderRadius: BorderRadius.circular(12),
        border: Border.all(color: const Color(0x2200B7FF)),
      ),
      child: Row(
        children: [
          const Icon(Icons.memory, size: 16, color: Color(0xFF00B7FF)),
          const SizedBox(width: 8),
          Expanded(
            child: Text(
              _provider,
              overflow: TextOverflow.ellipsis,
              style: const TextStyle(fontSize: 12, color: Colors.white70),
            ),
          ),
          IconButton(
            onPressed: _checkServer,
            icon: const Icon(Icons.refresh, size: 18),
            color: Colors.white54,
            tooltip: 'Refresh server',
          ),
        ],
      ),
    );
  }

  Widget _buildMessage(_ChatMessage message) {
    final alignment = message.isUser
        ? Alignment.centerRight
        : Alignment.centerLeft;

    final bubbleColor = message.isError
        ? const Color(0xFF32151A)
        : message.isUser
        ? const Color(0xFF063B55)
        : const Color(0xFF10151F);

    return Align(
      alignment: alignment,
      child: Container(
        constraints: const BoxConstraints(maxWidth: 340),
        margin: const EdgeInsets.only(bottom: 10),
        padding: const EdgeInsets.symmetric(horizontal: 15, vertical: 12),
        decoration: BoxDecoration(
          color: bubbleColor,
          borderRadius: BorderRadius.circular(18),
          border: Border.all(
            color: message.isUser
                ? const Color(0x3300B7FF)
                : const Color(0x221FFFFFF),
          ),
        ),
        child: Text(
          message.text,
          style: const TextStyle(
            fontSize: 15,
            height: 1.4,
            color: Colors.white,
          ),
        ),
      ),
    );
  }

  Widget _buildInputBar() {
    return Container(
      padding: const EdgeInsets.fromLTRB(12, 8, 12, 12),
      decoration: const BoxDecoration(color: Color(0xFF080B13)),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.end,
        children: [
          Expanded(
            child: TextField(
              controller: _controller,
              minLines: 1,
              maxLines: 5,
              textInputAction: TextInputAction.send,
              onSubmitted: (_) => _sendMessage(),
              decoration: InputDecoration(
                hintText: 'Message ELARA...',
                hintStyle: const TextStyle(color: Colors.white38),
                filled: true,
                fillColor: const Color(0xFF10151F),
                border: OutlineInputBorder(
                  borderRadius: BorderRadius.circular(24),
                  borderSide: BorderSide.none,
                ),
                contentPadding: const EdgeInsets.symmetric(
                  horizontal: 18,
                  vertical: 13,
                ),
              ),
            ),
          ),
          const SizedBox(width: 8),
          Container(
            decoration: const BoxDecoration(
              shape: BoxShape.circle,
              color: Color(0xFF00B7FF),
            ),
            child: IconButton(
              onPressed: _sending ? null : _sendMessage,
              icon: const Icon(Icons.arrow_upward, color: Colors.black),
              tooltip: 'Send',
            ),
          ),
        ],
      ),
    );
  }
}

class _ChatMessage {
  final String text;
  final bool isUser;
  final bool isError;

  const _ChatMessage({
    required this.text,
    required this.isUser,
    this.isError = false,
  });
}


