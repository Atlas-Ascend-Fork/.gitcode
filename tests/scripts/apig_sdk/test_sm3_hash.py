"""SM3 国密哈希实现单元测试(标准测试向量)"""
from apig_sdk import sm3_hash

# 标准 SM3 测试向量
SM3_VECTORS = [
    ("", "1ab21d8355cfa17f8e61194831e81a8f22bec8c728fefb747ed035eb5082aa2b"),
    ("abc", "66c7f0f462eeedd9d1f2d46bdc10e4e24167c4875cf2f7a2297da02b8f4ba8e0"),
    ("abcd" * 16, "debe9ff92275b8a138604889c18e5a4d6fdb70e5387e5765293dcba39c0c5732"),
]


def test_sm3_empty():
    assert sm3_hash.new_sm3_hash(b"").hexdigest() == SM3_VECTORS[0][1]


def test_sm3_abc():
    assert sm3_hash.new_sm3_hash(b"abc").hexdigest() == SM3_VECTORS[1][1]


def test_sm3_long():
    assert sm3_hash.new_sm3_hash(b"abcd" * 16).hexdigest() == SM3_VECTORS[2][1]


def test_sm3_update_incremental():
    """分次 update 与一次性等价"""
    h = sm3_hash.new_sm3_hash()
    h.update(b"abc")
    h.update(b"def")
    one = sm3_hash.new_sm3_hash(b"abcdef").hexdigest()
    assert h.hexdigest() == one


def test_sm3_digest_bytes():
    d = sm3_hash.new_sm3_hash(b"abc").digest()
    assert isinstance(d, bytes)
    assert len(d) == 32


def test_sm3_copy():
    h = sm3_hash.new_sm3_hash(b"abc")
    c = h.copy()
    assert c.hexdigest() == h.hexdigest()
    c.update(b"x")
    assert c.hexdigest() != h.hexdigest()
