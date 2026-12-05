from abc import ABC, abstractmethod


class ModelAdapter(ABC):
    @abstractmethod
    def normalize_tag(self, tag): ...

    @abstractmethod
    def serialize_positive(self, sections): ...

    @abstractmethod
    def serialize_negative(self, user_negative): ...

    @abstractmethod
    def validate_tag(self, tag): ...

    @abstractmethod
    def get_default_profile(self): ...
