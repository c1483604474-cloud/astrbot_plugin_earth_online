"""仅由机器人主人在私有终端运行。聊天侧只写待核对的身份，不接触手机连接码。"""

import getpass
import json
import os
import re
import secrets
import sys
import tempfile
import time
import warnings
from pathlib import Path

if __name__ == "__main__":
    from earth import Earth, Problem
else:
    from .earth import Earth, Problem

PLUGIN = "astrbot_plugin_earth_online"
RETRY = "请先用本人 QQ 好友私聊发「地球 连接」，再在十分钟内运行本机绑定。"
EXISTS = "已有连接，请查「地球 状态」。换绑前先在 App 断开，再查状态。"


def prepare(engine, identity):
    """只保存个人私聊身份和短期核对标记，禁止覆盖已有授权。"""
    with engine.lock:
        try:
            if engine.load(identity):
                return EXISTS
            folder = engine.folder
            folder.mkdir(mode=0o700, parents=True, exist_ok=True)
            folder.chmod(0o700)
            tag = secrets.token_hex(4).upper()
            with tempfile.NamedTemporaryFile(
                dir=folder, mode="w", delete=False
            ) as stream:
                tmp = Path(stream.name)
                try:
                    json.dump(
                        {"identity": identity, "tag": tag, "until": time.time() + 600},
                        stream,
                    )
                    stream.close()
                    tmp.replace(folder / "pair-request.json")
                finally:
                    tmp.unlink(missing_ok=True)
            return (
                f"本次核对标记 {tag}（10 分钟内有效）。请在机器人本机按插件说明运行 bind.py，"
                "核对标记后在终端输入手机连接码。不要把码发到 QQ。"
            )
        except Problem as exc:
            return str(exc)
        except OSError:
            return "无法准备连接，请检查插件数据目录权限。"


def read_request(path):
    if path.is_symlink() or not path.is_file():
        raise Problem(RETRY)
    if os.name == "posix" and (
        path.stat().st_uid != os.getuid() or path.stat().st_mode & 0o077
    ):
        raise Problem("请用运行机器人的系统账户重新发起连接。")
    data = json.loads(path.read_text(encoding="utf-8"))
    who = data["identity"]
    if (
        not isinstance(who, list)
        or len(who) != 4
        or not all(isinstance(i, str) and i for i in who)
        or who[0] not in {"aiocqhttp", "qq_official", "qq_official_webhook"}
        or not re.fullmatch(r"[0-9A-F]{8}", data["tag"])
        or not 0 < data["until"] - time.time() <= 600
    ):
        raise Problem(RETRY)
    return data


def pair(folder):
    """输入只经过终端和固定 HTTPS 接口。不给进程参数、配置文件或聊天记录留副本。"""
    if not sys.stdin.isatty() or not sys.stderr.isatty():
        return "需要可隐藏输入的交互终端，不能通过管道或重定向绑定。"
    folder = Path(folder)
    if folder.is_symlink() or folder.parent.is_symlink():
        return "数据目录异常，已停止。"
    path = folder / "pair-request.json"
    try:
        data = read_request(path)
        engine = Earth(folder)
        if engine.load(data["identity"]):
            return EXISTS
        with warnings.catch_warnings():
            # getpass 在某些环境会退回明文输入，这里必须中止。
            warnings.simplefilter("error", getpass.GetPassWarning)
            code = getpass.getpass(
                f"核对标记 {data['tag']}，与本人 QQ 回复一致才输入手机六位码（不显示），否则回车退出："
            ).strip()
        if not re.fullmatch(r"[0-9]{6}", code):
            return "已取消，未提交。只接受六位数字。"
        if read_request(path) != data:
            return RETRY
        path.unlink()
        return engine.handle(data["identity"], "地球Online 连接码 " + code)
    except Problem as exc:
        return str(exc)
    except (getpass.GetPassWarning, EOFError, KeyboardInterrupt):
        return "未取得安全输入，已取消。"
    except (OSError, ValueError, KeyError, TypeError):
        return RETRY


if __name__ == "__main__":
    here = Path(__file__).resolve().parent
    if (
        len(sys.argv) != 1
        or here.parent.name != "plugins"
        or here.parent.parent.name != "data"
    ):
        raise SystemExit("请从 AstrBot 已安装的插件目录运行 bind.py，不附加参数。")
    print(pair(here.parent.parent / "plugin_data" / PLUGIN))
