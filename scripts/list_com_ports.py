"""列出当前串口，方便填写 config.json 的 serial_port。"""

from __future__ import annotations


def main() -> None:
    try:
        from serial.tools import list_ports
    except ImportError:
        print("请先: pip install pyserial")
        return

    ports = list(list_ports.comports())
    if not ports:
        print("未发现任何 COM 口。请插入 Arduino 后再试。")
        return

    print("可用串口：")
    for p in ports:
        print(f"  {p.device:6}  {p.description}  [{p.hwid}]")
    print()
    print('把对应端口填进 config.json，例如: "serial_port": "COM3"')


if __name__ == "__main__":
    main()
