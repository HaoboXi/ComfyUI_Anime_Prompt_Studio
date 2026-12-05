from copy import deepcopy

from .base import ModelAdapter
from ..core.schema import text, validate_profile
from ..core.serializer import serialize


class IllustriousXLAdapter(ModelAdapter):
    def __init__(self, profile):
        self.profile = deepcopy(validate_profile(profile))

    def normalize_tag(self, tag):
        return text(tag, "tag", False).strip()

    def validate_tag(self, tag):
        self.normalize_tag(tag)
        return True

    def serialize_positive(self, sections):
        return serialize(self.normalize_tag(tag) for section in self.profile["positive_order"]
                         for tag in sections.get(section, []) if tag.strip())

    def serialize_negative(self, user_negative):
        return serialize([*self.profile["negative"], user_negative])

    def get_default_profile(self):
        return deepcopy(self.profile)
