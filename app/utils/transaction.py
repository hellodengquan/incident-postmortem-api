from contextlib import contextmanager
from sqlalchemy.orm import Session
from typing import Optional, List


class NestedTransaction:
    def __init__(self, db: Session):
        self.db = db
        self._savepoint_stack: List[str] = []
        self._counter = 0

    @property
    def depth(self) -> int:
        return len(self._savepoint_stack)

    def _next_name(self) -> str:
        self._counter += 1
        return f"sp_{self._counter}"

    def begin_savepoint(self, name: Optional[str] = None) -> str:
        name = name or self._next_name()
        self.db.execute(f"SAVEPOINT {name}")
        self._savepoint_stack.append(name)
        return name

    def rollback_savepoint(self, name: Optional[str] = None) -> None:
        if not self._savepoint_stack:
            raise RuntimeError("No active savepoint")
        if name is None:
            name = self._savepoint_stack[-1]
        if name not in self._savepoint_stack:
            raise ValueError(f"Savepoint '{name}' not found")
        self.db.execute(f"ROLLBACK TO SAVEPOINT {name}")
        idx = self._savepoint_stack.index(name)
        self._savepoint_stack = self._savepoint_stack[: idx + 1]

    def release_savepoint(self, name: Optional[str] = None) -> None:
        if not self._savepoint_stack:
            raise RuntimeError("No active savepoint to release")
        if name is None:
            name = self._savepoint_stack.pop()
        else:
            if name not in self._savepoint_stack:
                raise ValueError(f"Savepoint '{name}' not found")
            idx = self._savepoint_stack.index(name)
            self._savepoint_stack = self._savepoint_stack[:idx] + self._savepoint_stack[idx + 1 :]
        self.db.execute(f"RELEASE SAVEPOINT {name}")

    def rollback_all(self) -> None:
        while self._savepoint_stack:
            name = self._savepoint_stack.pop()
            self.db.execute(f"ROLLBACK TO SAVEPOINT {name}")

    @contextmanager
    def savepoint(self, name: Optional[str] = None):
        sp_name = self.begin_savepoint(name)
        try:
            yield sp_name
            self.release_savepoint(sp_name)
        except Exception:
            self.rollback_savepoint(sp_name)
            raise

    @contextmanager
    def transaction(self):
        try:
            yield self
            if self._savepoint_stack:
                while self._savepoint_stack:
                    name = self._savepoint_stack.pop()
                    self.db.execute(f"RELEASE SAVEPOINT {name}")
            self.db.commit()
        except Exception:
            if self._savepoint_stack:
                self.rollback_all()
            self.db.rollback()
            raise


def get_nested_transaction(db: Session) -> NestedTransaction:
    return NestedTransaction(db)
