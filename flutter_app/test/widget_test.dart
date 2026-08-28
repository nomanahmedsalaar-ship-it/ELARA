import 'package:flutter_test/flutter_test.dart';

import 'package:elara_app/main.dart';

void main() {
  testWidgets('ELARA chat screen renders', (WidgetTester tester) async {
    await tester.pumpWidget(const ElaraApp());

    expect(find.text('ELARA'), findsOneWidget);
    expect(find.text('Ready when you are'), findsOneWidget);
    expect(find.text('Message ELARA'), findsOneWidget);
  });
}
