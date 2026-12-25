from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .channels import BaseChannel
    from .frequencies import BaseFrequency
    from .types import NotificationType


class NotificationRegistry:
    """
    Central registry for notification types, channels, and email frequencies.
    Allows apps to register their own notification types and delivery channels.
    """

    def __init__(self) -> None:
        self._type_classes: dict[str, type[NotificationType]] = {}
        self._channel_classes: dict[str, type[BaseChannel]] = {}
        self._frequency_classes: dict[str, type[BaseFrequency]] = {}
        self._registered_class_ids: set[int] = set()

    def _register(self, cls, base_class, registry_dict: dict, class_type_name: str, force: bool = False) -> None:
        """Generic registration method for all registry types"""
        class_id = id(cls)
        if class_id in self._registered_class_ids and not force:
            return  # Already registered this class

        if not (isinstance(cls, type) and issubclass(cls, base_class)):
            raise TypeError(f"Must register a {class_type_name} subclass")

        if not hasattr(cls, "key") or not cls.key:
            raise ValueError(f"{class_type_name} class must have a key attribute")

        previous = registry_dict.get(cls.key)
        if previous is not None and previous is not cls:
            # replaced class must be registrable again later
            self._registered_class_ids.discard(id(previous))
        registry_dict[cls.key] = cls
        self._registered_class_ids.add(class_id)

    def _unregister(self, registry_dict: dict, cls: type) -> bool:
        if registry_dict.get(cls.key) is not cls:
            return False
        del registry_dict[cls.key]
        self._registered_class_ids.discard(id(cls))
        return True

    def _clear(self, registry_dict: dict) -> None:
        for cls in registry_dict.values():
            self._registered_class_ids.discard(id(cls))
        registry_dict.clear()

    def register_type(self, notification_type_class: type[NotificationType], force: bool = False) -> None:
        """Register a notification type class"""
        from .types import NotificationType

        self._register(notification_type_class, NotificationType, self._type_classes, "NotificationType", force)

    def register_channel(self, channel_class: type[BaseChannel], force: bool = False) -> None:
        """Register a notification channel class"""
        from .channels import BaseChannel

        self._register(channel_class, BaseChannel, self._channel_classes, "BaseChannel", force)

    def register_frequency(self, frequency_class: type[BaseFrequency], force: bool = False) -> None:
        """Register a frequency option class"""
        from .frequencies import BaseFrequency

        self._register(frequency_class, BaseFrequency, self._frequency_classes, "BaseFrequency", force)

    def get_type(self, key: str) -> type[NotificationType]:
        """Get a registered notification type class by key"""
        return self._type_classes[key]

    def get_channel(self, key: str) -> type[BaseChannel]:
        """Get a registered channel class by key"""
        return self._channel_classes[key]

    def get_frequency(self, key: str) -> type[BaseFrequency]:
        """Get a registered frequency class by key"""
        return self._frequency_classes[key]

    def get_all_types(self) -> list[type[NotificationType]]:
        """Get all registered notification type classes"""
        return list(self._type_classes.values())

    def get_all_channels(self) -> list[type[BaseChannel]]:
        """Get all registered channel classes"""
        return list(self._channel_classes.values())

    def get_all_frequencies(self) -> list[type[BaseFrequency]]:
        """Get all registered frequency classes"""
        return list(self._frequency_classes.values())

    def get_realtime_frequencies(self) -> list[type[BaseFrequency]]:
        """Get all frequencies marked as realtime"""
        return [cls for cls in self._frequency_classes.values() if cls.is_realtime]

    def unregister_type(self, type_class: type[NotificationType]) -> bool:
        """
        Unregister a notification type by class.

        Args:
            type_class: The notification type class to remove

        Returns:
            bool: True if a type was removed, False if key didn't exist
        """
        return self._unregister(self._type_classes, type_class)

    def unregister_channel(self, channel_class: type[BaseChannel]) -> bool:
        """
        Unregister a channel by class.

        Args:
            channel_class: The channel class to remove

        Returns:
            bool: True if a channel was removed, False if key didn't exist
        """
        return self._unregister(self._channel_classes, channel_class)

    def unregister_frequency(self, frequency_class: type[BaseFrequency]) -> bool:
        """
        Unregister a frequency by class.

        Args:
            frequency_class: The frequency class to remove

        Returns:
            bool: True if a frequency was removed, False if key didn't exist
        """
        return self._unregister(self._frequency_classes, frequency_class)

    def clear_types(self) -> None:
        """Remove all registered notification types."""
        self._clear(self._type_classes)

    def clear_channels(self) -> None:
        """Remove all registered channels."""
        self._clear(self._channel_classes)

    def clear_frequencies(self) -> None:
        """Remove all registered frequencies."""
        self._clear(self._frequency_classes)


# Global registry instance
registry = NotificationRegistry()
