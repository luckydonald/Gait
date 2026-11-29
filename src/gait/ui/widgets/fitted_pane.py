"""Keep a scrolling list within the space left by its siblings."""

from textual.containers import Vertical
from textual.events import Resize

from gait.ui.widgets.select_list import SelectList


class FittedPane(Vertical):
    def __init__(self, *, id: str | None = None, minimum_list_height: int = 3) -> None:
        super().__init__(id=id)
        self.minimum_list_height = minimum_list_height

    def on_resize(self, event: Resize) -> None:
        self.refit()

    def refit(self) -> None:
        self.call_after_refresh(self.fit_list)

    def fit_list(self) -> None:
        if not self.is_attached or not self.screen.is_current:
            return
        listing = self.get_child_by_type(SelectList)
        reserved_height = sum(
            child.outer_size.height + child.styles.margin.height
            for child in self.displayed_children if child is not listing
        )
        listing.styles.max_height = max(self.minimum_list_height, self.content_region.height - reserved_height)
