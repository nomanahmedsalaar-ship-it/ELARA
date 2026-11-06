from dataclasses import dataclass

@dataclass(frozen=True)
class Base:
    a: str
    b: int = 1

@dataclass(frozen=True)
class ChildA(Base):
    c: str

try:
    ChildA("x", c="y")
    print("A ok")
except TypeError as e:
    print("A fails:", str(e)[:80])

@dataclass(frozen=True, kw_only=True)
class BaseB:
    a: str
    b: int = 1

@dataclass(frozen=True, kw_only=True)
class ChildB(BaseB):
    c: str

try:
    o = ChildB("x", c="y")
    print("B ok:", o)
except Exception as e:
    print("B fails:", e)


class BaseC:
    a: str
    b: int = 1

@dataclass(frozen=True)
class ChildC(BaseC):
    c: str

try:
    o = ChildC("x", c="y")
    print("C ok:", o)
except Exception as e:
    print("C fails:", e)
