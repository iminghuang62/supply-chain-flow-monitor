"""One small live sample using production's frozen-scope safeguards."""

from pipeline.extract_mvp import main


if __name__ == "__main__":
    main(["--execute", "--month", "2025-01", "--port", "2704", "--hs2", "84", "--limit", "1"])
