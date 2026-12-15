"""Public building classes, independent of simulation-engine dependencies."""

from enum import Enum


class BuildingType(str, Enum):
    """Building type assigned from the register purpose codes.

    Each member is a string, so it compares equal to its value and can be used
    directly as a query filter.

    Examples
    --------
    Choose a type from its stored value and find the EPSM Data archetype family.

    >>> from epsm_db import BuildingType
    >>> BuildingType("multi_family") is BuildingType.RESIDENTIAL_MULTIFAMILY
    True
    >>> BuildingType.RESIDENTIAL_MULTIFAMILY.archetype_category
    'multi_family'
    """

    RESIDENTIAL_SINGLE_FAMILY = "single_family"
    RESIDENTIAL_MULTIFAMILY = "multi_family"
    SCHOOL = "school"
    OFFICE = "office"
    INDUSTRIAL = "industrial"
    COMPLEMENTARY = "complementary"
    OTHER = "other"
    UNKNOWN = "unknown"

    @property
    def archetype_category(self):
        """EPSM Data archetype category for this type.

        Returns
        -------
        str
            ``single_family``, ``multi_family``, ``school`` or ``office``, or
            ``generic`` for every other type, which borrows multi-family fabric.

        Examples
        --------
        >>> from epsm_db import BuildingType
        >>> BuildingType.INDUSTRIAL.archetype_category
        'generic'
        """
        return (
            self.value
            if self.value in {"single_family", "multi_family", "school", "office"}
            else "generic"
        )


# Optional notebook-friendly spelling; members remain ordinary Enum members.
building_type = BuildingType
