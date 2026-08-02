/*
 * TF 选牌助手 - USB HID 硬件按键桥
 * 板型：Arduino Leonardo / Pro Micro / 其它 ATmega32U4
 *
 * 协议（115200）：TAP:<key>:<hold_ms>\n
 * 例：TAP:w:80
 */

#include <Keyboard.h>

void setup() {
  Serial.begin(115200);
  while (!Serial) {
    ; // Leonardo 等待串口
  }
  Keyboard.begin();
}

void tapKey(const String& key, int holdMs) {
  if (key.length() == 1) {
    char c = key.charAt(0);
    Keyboard.press(c);
    delay(constrain(holdMs, 10, 500));
    Keyboard.release(c);
    return;
  }

  // 功能键可按需扩展
  if (key == "esc" || key == "escape") {
    Keyboard.press(KEY_ESC);
    delay(constrain(holdMs, 10, 500));
    Keyboard.release(KEY_ESC);
  }
}

void loop() {
  if (!Serial.available()) {
    return;
  }
  String line = Serial.readStringUntil('\n');
  line.trim();
  if (!line.startsWith("TAP:")) {
    return;
  }

  // TAP:w:80
  int p1 = line.indexOf(':');
  int p2 = line.indexOf(':', p1 + 1);
  if (p1 < 0 || p2 < 0) {
    return;
  }
  String key = line.substring(p1 + 1, p2);
  int holdMs = line.substring(p2 + 1).toInt();
  key.toLowerCase();
  tapKey(key, holdMs);
}
