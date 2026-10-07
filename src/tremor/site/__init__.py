"""Static site builder for Tremor. No backend, no database, no auth.

Every rendered page goes through the forbidden-fields + advisory-verb gate
before bytes are written, and the license gate refuses to publish any page
that would carry research_only-derived content when `shareable=True`.
"""

from tremor.site.build import BuildResult, SiteBuildError, build_site

__all__ = ["BuildResult", "SiteBuildError", "build_site"]
