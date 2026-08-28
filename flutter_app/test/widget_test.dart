import 'package:flutter_test/flutter_test.dart';

import 'package:elara_app/main.dart';

void main() {
  testWidgets('ELARA chat screen renders', (WidgetTester tester) async {
    await tester.pumpWidget(const ElaraApp());

    expect(find.text('ELARA'), findsOneWidget);
    expect(find.text('Ready when you are'), findsOneWidget);
    expect(find.text('Message ELARA'), findsOneWidget);
  });

  testWidgets('live voice opens as a separate screen', (
    WidgetTester tester,
  ) async {
    await tester.pumpWidget(const ElaraApp());

    await tester.tap(find.byTooltip('Open live voice'));
    await tester.pumpAndSettle();

    expect(find.text('ELARA Live Voice'), findsOneWidget);
    expect(find.text('Hey Elara'), findsOneWidget);
    expect(find.text('Start live'), findsOneWidget);
    expect(find.byTooltip('Mute microphone'), findsOneWidget);
    expect(find.byTooltip('Mute speaker'), findsOneWidget);
  });
}
