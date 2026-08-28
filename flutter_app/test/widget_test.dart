import 'package:flutter_test/flutter_test.dart';

import 'package:elara_app/main.dart';

void main() {
  testWidgets('ELARA chat screen renders', (WidgetTester tester) async {
    await tester.pumpWidget(const ElaraApp());

    expect(find.text('ELARA'), findsOneWidget);
    expect(find.text('Ready when you are'), findsOneWidget);
    expect(find.text('Message ELARA'), findsOneWidget);
  });

  testWidgets('live session controls can start and stop', (
    WidgetTester tester,
  ) async {
    await tester.pumpWidget(const ElaraApp());

    expect(find.text('Hey Elara'), findsOneWidget);
    expect(find.text('Start live'), findsOneWidget);

    await tester.tap(find.text('Start live'));
    await tester.pump();

    expect(find.text('End session'), findsOneWidget);
    expect(find.text('Standby'), findsOneWidget);
    expect(find.byTooltip('Mute microphone'), findsOneWidget);
    expect(find.byTooltip('Mute speaker'), findsOneWidget);

    await tester.tap(find.text('End session'));
    await tester.pump();

    expect(find.text('Start live'), findsOneWidget);
  });
}
