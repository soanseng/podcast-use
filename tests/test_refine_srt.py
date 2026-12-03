from __future__ import annotations

import pytest

from refine_srt_groq import refine_batch


class _Msg:
    def __init__(self, content: str) -> None:
        self.content = content
        self.reasoning_content = None


class _Choice:
    def __init__(self, content: str, finish_reason: str | None = None) -> None:
        self.message = _Msg(content)
        self.finish_reason = finish_reason


class _Response:
    def __init__(self, content: str, finish_reason: str | None = None) -> None:
        self.choices = [_Choice(content, finish_reason)]


class _Completions:
    def __init__(self, script: list[object]) -> None:
        self.script = list(script)
        self.calls: list[dict] = []

    def create(self, **kwargs: object) -> object:
        self.calls.append(kwargs)
        item = self.script.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


class _Client:
    def __init__(self, script: list[object]) -> None:
        completions = _Completions(script)
        self.completions = completions
        self.chat = type("Chat", (), {"completions": completions})()


def _cues(count: int = 1) -> list[dict]:
    return [
        {"index": index, "timing": f"00:00:0{index},000 --> 00:00:0{index},900", "text": f"歡迎收聽西心事務所第{index}集"}
        for index in range(1, count + 1)
    ]


def _payload(count: int = 1) -> str:
    # A typical ASR fix: 西心 -> 析心 plus punctuation.
    items = ",".join(f'{{"index":{i},"text":"歡迎收聽析心事務所第{i}集。"}}' for i in range(1, count + 1))
    return "{" + f'"cues":[{items}]' + "}"


def test_refine_batch_preserves_indexes_and_timings() -> None:
    client = _Client([_Response(_payload(2))])
    output = refine_batch(
        client=client,
        model="m",
        fallback_model=None,
        cues=_cues(2),
        language="zh-Hant",
        glossary_terms=[],
        reference_context="",
    )
    assert [item["index"] for item in output] == [1, 2]
    assert output[0]["timing"] == _cues(2)[0]["timing"]
    assert output[0]["text"] == "歡迎收聽析心事務所第1集。"


def test_refine_batch_local_defaults_disable_thinking_and_json_mode() -> None:
    client = _Client([_Response(_payload(1))])
    refine_batch(
        client=client,
        model="qwen36-genesis",
        fallback_model=None,
        cues=_cues(1),
        language="zh-Hant",
        glossary_terms=[],
        reference_context="",
        json_mode=False,
        disable_thinking=True,
        max_tokens=4096,
    )
    call = client.completions.calls[0]
    assert "response_format" not in call
    assert "chat_template_kwargs" not in call
    assert call["extra_body"] == {"chat_template_kwargs": {"enable_thinking": False}}
    assert call["max_tokens"] == 4096


def test_refine_batch_drops_thinking_toggle_when_provider_rejects_it() -> None:
    client = _Client(
        [
            TypeError("Completions.create() got an unexpected keyword argument 'chat_template_kwargs'"),
            _Response(_payload(1)),
        ]
    )
    output = refine_batch(
        client=client,
        model="m",
        fallback_model=None,
        cues=_cues(1),
        language="zh-Hant",
        glossary_terms=[],
        reference_context="",
        json_mode=False,
        disable_thinking=True,
    )
    assert output[0]["text"] == "歡迎收聽析心事務所第1集。"
    assert len(client.completions.calls) == 2
    assert "extra_body" not in client.completions.calls[1]


def test_refine_batch_retries_without_json_mode_on_rejection() -> None:
    client = _Client(
        [
            ValueError("response_format is not supported"),
            _Response(_payload(1)),
        ]
    )
    refine_batch(
        client=client,
        model="m",
        fallback_model=None,
        cues=_cues(1),
        language="zh-Hant",
        glossary_terms=[],
        reference_context="",
    )
    assert client.completions.calls[0]["response_format"] == {"type": "json_object"}
    assert "response_format" not in client.completions.calls[1]


def test_refine_batch_retries_on_empty_completion() -> None:
    client = _Client([_Response(""), _Response(_payload(1))])
    output = refine_batch(
        client=client,
        model="m",
        fallback_model=None,
        cues=_cues(1),
        language="zh-Hant",
        glossary_terms=[],
        reference_context="",
    )
    assert output[0]["text"] == "歡迎收聽析心事務所第1集。"
    retry = client.completions.calls[1]
    assert "response_format" not in retry
    assert retry["max_tokens"] >= 4096


def test_refine_batch_rejects_cue_count_change() -> None:
    client = _Client([_Response(_payload(2))])
    with pytest.raises(RuntimeError):
        refine_batch(
            client=client,
            model="m",
            fallback_model=None,
            cues=_cues(1),
            language="zh-Hant",
            glossary_terms=[],
            reference_context="",
        )


def test_chat_json_retries_on_truncated_completion() -> None:
    from refine_srt_groq import chat_json

    client = _Client(
        [
            _Response('{"cues":[{"index":1,"text":"半截', finish_reason="length"),
            _Response('{"cues":[{"index":1,"text":"完整的"}]}'),
        ]
    )
    payload = chat_json(
        client,
        "qwen36-genesis",
        [{"role": "user", "content": "x"}],
        json_mode=False,
        disable_thinking=True,
        max_tokens=4096,
    )
    assert payload["cues"][0]["text"] == "完整的"
    retry = client.completions.calls[1]
    assert retry["max_tokens"] >= 8192


def test_chat_json_retries_on_unparsable_json() -> None:
    from refine_srt_groq import chat_json

    client = _Client(
        [
            _Response('{"cues":[{"index":1,"text":"缺右括號'),
            _Response('{"cues":[{"index":1,"text":"第二次好"}]}'),
        ]
    )
    payload = chat_json(
        client,
        "m",
        [{"role": "user", "content": "x"}],
        json_mode=False,
        max_tokens=1000,
    )
    assert payload["cues"][0]["text"] == "第二次好"
    assert client.completions.calls[1]["max_tokens"] >= 4000


def test_chat_json_sends_and_drops_reasoning_effort() -> None:
    from refine_srt_groq import chat_json

    client = _Client(
        [
            _Response('{"ok":true}'),
        ]
    )
    payload = chat_json(
        client,
        "deepseek-v4.1",
        [{"role": "user", "content": "x"}],
        json_mode=False,
        reasoning_effort="none",
    )
    assert payload == {"ok": True}
    assert client.completions.calls[0]["reasoning_effort"] == "none"


def test_chat_json_drops_reasoning_on_rejection() -> None:
    from refine_srt_groq import chat_json

    client = _Client(
        [
            ValueError("Unsupported parameter: reasoning_effort"),
            _Response('{"ok":true}'),
        ]
    )
    payload = chat_json(
        client,
        "m",
        [{"role": "user", "content": "x"}],
        json_mode=False,
        reasoning_effort="low",
    )
    assert payload == {"ok": True}
    assert "reasoning_effort" not in client.completions.calls[1]


def test_reasoning_fallbacks_prefer_off_then_low() -> None:
    from refine_srt_groq import reasoning_fallbacks

    vocab = (
        'Error code: 400 - {\'error\': {\'message\': \'Invalid option: expected one of '
        '"off"|"low"|"medium"|"high"|"xhigh"|"max"\', \'type\': \'invalid_request_error\', '
        "\'param\': \'reasoning_effort\'}}"
    )
    assert reasoning_fallbacks("none", vocab) == ["off", "low"]
    assert reasoning_fallbacks("none", "Unsupported parameter: reasoning_effort") == ["low"]
    assert reasoning_fallbacks("low", vocab) == []


def test_chat_json_retries_low_when_thinking_cannot_be_disabled() -> None:
    from refine_srt_groq import chat_json

    # glm-5.3-flash rejects both the commandcode vocabulary value and "off" itself;
    # dropping the parameter would let it think and burn the whole budget, so the
    # cheapest accepted effort has to win.
    client = _Client(
        [
            ValueError(
                'Error code: 400 - {\'error\': {\'message\': \'Invalid option: expected one of '
                '"off"|"low"|"medium"|"high"|"xhigh"|"max"\', \'type\': \'invalid_request_error\', '
                "\'param\': \'reasoning_effort\'}}"
            ),
            ValueError('Model "z-ai/glm-5.3-flash" does not support reasoning_effort "off".'),
            _Response('{"ok":true}'),
        ]
    )
    payload = chat_json(
        client,
        "z-ai/glm-5.3-flash",
        [{"role": "user", "content": "x"}],
        json_mode=False,
        reasoning_effort="none",
    )
    assert payload == {"ok": True}
    assert client.completions.calls[1]["reasoning_effort"] == "off"
    assert client.completions.calls[2]["reasoning_effort"] == "low"


def _refine(cues: list[dict], texts: list[str]) -> list[dict]:
    import json

    reply = json.dumps({"cues": [{"index": c["index"], "text": t} for c, t in zip(cues, texts)]}, ensure_ascii=False)
    return refine_batch(
        client=_Client([_Response(reply)]),
        model="m",
        fallback_model=None,
        cues=cues,
        language="zh-Hant",
        glossary_terms=[],
        reference_context="",
    )


def _plain(*texts: str) -> list[dict]:
    return [
        {"index": i, "timing": f"00:00:0{i},000 --> 00:00:0{i},900", "text": t} for i, t in enumerate(texts, start=1)
    ]


def test_refine_batch_rejects_a_batch_the_model_replaced() -> None:
    # 261203: the model answered a reel batch with the episode's opening lines.
    cues = _plain("他那時候就特地來了郵院就是", "有時候阻礙你的就是這些制度", "比如說你在實驗室要寫論文")
    output = _refine(cues, ["他那時候就特地來了友院，", "大家好，今天也要來講一下，", "為什麼我要出這本書的心情。"])
    assert output[0]["text"] == "他那時候就特地來了友院，"  # the real correction survives
    assert output[1]["text"] == "有時候阻礙你的就是這些制度"
    assert output[2]["text"] == "比如說你在實驗室要寫論文"


def test_refine_batch_keeps_a_lone_full_cue_fix() -> None:
    # 261203 closing line: 月至初滿 is the ASR for 悅知出版; no character in common.
    cues = _plain("十二月十七號", "月至初滿", "那再麻煩大家")
    output = _refine(cues, ["十二月十七號，", "悅知出版。", "那再麻煩大家，"])
    assert [c["text"] for c in output] == ["十二月十七號，", "悅知出版。", "那再麻煩大家，"]


def test_local_refine_sends_the_completion_budget(tmp_path, monkeypatch) -> None:
    import sys

    import refine_srt_local

    srt = tmp_path / "final.srt"
    srt.write_text("1\n00:00:01,000 --> 00:00:02,000\n大家好\n\n2\n00:00:02,000 --> 00:00:03,000\n謝謝\n", encoding="utf-8")
    seen: list[int | None] = []

    def fake_refine_batch(**kwargs):
        seen.append(kwargs.get("max_tokens"))
        return [{"index": c["index"], "timing": c["timing"], "text": c["text"]} for c in kwargs["cues"]]

    monkeypatch.setattr(refine_srt_local, "refine_batch", fake_refine_batch)
    monkeypatch.setattr(refine_srt_local.local_llm, "make_refine_client", lambda **_: object())
    monkeypatch.setattr(sys, "argv", ["refine_srt_local.py", str(srt), "--max-tokens", "9000"])

    refine_srt_local.main()

    assert seen == [9000]  # was dropped: the model ran on its default budget and truncated batches
