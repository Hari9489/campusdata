"""Create the missing tables. Can be run several times without deleting anything."""
from app import models  # noqa: F401  (import the models so that the tables are known)
from app.database import Base, engine


def main() -> None:
    Base.metadata.create_all(engine)
    print("Tables ready:", ", ".join(sorted(Base.metadata.tables)))


if __name__ == "__main__":
    main()
