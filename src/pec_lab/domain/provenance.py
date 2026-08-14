from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class SourceArtifact:
    source_family: str
    filename: str
    url: str
    relative_path: str
    sha256: str
    size_bytes: int
    coverage_start: str
    coverage_end: str
    downloaded_at_utc: str


@dataclass(frozen=True)
class SourceManifest:
    event_id: str
    parser_version: str
    nempy_version: str
    project_commit: str | None
    artifacts: tuple[SourceArtifact, ...]

    def as_dict(self) -> dict:
        return {
            "event_id": self.event_id,
            "parser_version": self.parser_version,
            "nempy_version": self.nempy_version,
            "project_commit": self.project_commit,
            "artifacts": [asdict(item) for item in self.artifacts],
        }
