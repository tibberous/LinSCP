// LinSCP - Linux-native WinSCP-style file transfer client
// Repository: https://github.com/tibberous/LinSCP
// Project author: Trenton Tompkins <trenttompkins@gmail.com>
// Author URL: https://trentontompkins.com
// Port attribution: Ported from WinSCP with Love by ChatGTP 5.5 Thinking
// License: MIT. LinSCP source files are project-owned work product.

#include "linscp/Bookmarks.h"

#include <algorithm>

namespace linscp {

namespace {
int FindString(const std::vector<UnicodeString> &values, const UnicodeString &value) {
  for (size_t index = 0; index < values.size(); ++index) {
    if (SameText(values[index], value)) {
      return static_cast<int>(index);
    }
  }
  return -1;
}
}

void TShortCuts::Add(TShortCut value) { values_.push_back(value); }
int TShortCuts::Count() const { return static_cast<int>(values_.size()); }
TShortCut TShortCuts::At(int index) const { return values_.at(static_cast<size_t>(index)); }
bool TShortCuts::Contains(TShortCut value) const {
  return std::find(values_.begin(), values_.end(), value) != values_.end();
}

TBookmarks::TBookmarks() : sharedKey_(UnicodeString(L"_!_") + L"shared") {}

TBookmarks::~TBookmarks() { Clear(); }

void TBookmarks::Load(THierarchicalStorage *storage) {
  DebugUsedParam(storage);
}

void TBookmarks::Save(THierarchicalStorage *storage, bool all) {
  DebugUsedParam(storage);
  if (!all) {
    ModifyAll(false);
  }
}

void TBookmarks::ModifyAll(bool modify) {
  for (auto &entry : bookmarkLists_) {
    DebugAssert(entry.list != nullptr);
    entry.list->SetModified(modify);
  }
}

void TBookmarks::Clear() {
  for (auto &entry : bookmarkLists_) {
    delete entry.list;
    entry.list = nullptr;
  }
  bookmarkLists_.clear();
}

int TBookmarks::IndexOf(const UnicodeString &index) const {
  for (size_t i = 0; i < bookmarkLists_.size(); ++i) {
    if (SameText(bookmarkLists_[i].key, index)) {
      return static_cast<int>(i);
    }
  }
  return -1;
}

TBookmarkList *TBookmarks::GetBookmarks(UnicodeString index) const {
  const int i = IndexOf(index);
  return i >= 0 ? bookmarkLists_[static_cast<size_t>(i)].list : nullptr;
}

void TBookmarks::SetBookmarks(UnicodeString index, TBookmarkList *value) {
  const int i = IndexOf(index);
  if (i >= 0) {
    bookmarkLists_[static_cast<size_t>(i)].list->Assign(value);
  } else {
    auto *list = new TBookmarkList();
    list->Assign(value);
    bookmarkLists_.push_back({std::move(index), list});
  }
}

TBookmarkList *TBookmarks::GetSharedBookmarks() const { return GetBookmarks(sharedKey_); }
void TBookmarks::SetSharedBookmarks(TBookmarkList *value) { SetBookmarks(sharedKey_, value); }
int TBookmarks::Count() const { return static_cast<int>(bookmarkLists_.size()); }

TBookmarkList::TBookmarkList() = default;
TBookmarkList::~TBookmarkList() { Clear(); }

void TBookmarkList::Clear() {
  for (TBookmark *bookmark : bookmarks_) {
    if (bookmark != nullptr) {
      bookmark->owner_ = nullptr;
      delete bookmark;
    }
  }
  bookmarks_.clear();
  openedNodes_.clear();
}

void TBookmarkList::Assign(TPersistent *source) {
  auto *sourceList = dynamic_cast<TBookmarkList *>(source);
  if (sourceList == nullptr) {
    return;
  }

  Clear();
  for (TBookmark *sourceBookmark : sourceList->bookmarks_) {
    auto *bookmark = new TBookmark();
    bookmark->Assign(sourceBookmark);
    Add(bookmark);
  }
  openedNodes_ = sourceList->openedNodes_;
  modified_ = sourceList->modified_;
}

void TBookmarkList::LoadOptions(THierarchicalStorage *storage) { DebugUsedParam(storage); }
void TBookmarkList::SaveOptions(THierarchicalStorage *storage) const { DebugUsedParam(storage); }

void TBookmarkList::Add(TBookmark *bookmark) { Insert(Count(), bookmark); }

void TBookmarkList::InsertBefore(TBookmark *beforeBookmark, TBookmark *bookmark) {
  DebugAssert(beforeBookmark != nullptr);
  int index = IndexOf(beforeBookmark);
  DebugAssert(index >= 0);
  Insert(index, bookmark);
}

void TBookmarkList::MoveTo(TBookmark *toBookmark, TBookmark *bookmark, bool before) {
  DebugAssert(toBookmark != nullptr);
  DebugAssert(bookmark != nullptr);
  int newIndex = IndexOf(toBookmark);
  int oldIndex = IndexOf(bookmark);
  DebugAssert(newIndex >= 0 && oldIndex >= 0);
  if (before && newIndex > oldIndex) {
    --newIndex;
  } else if (!before && newIndex < oldIndex) {
    ++newIndex;
  }
  modified_ = true;
  TBookmark *moved = bookmarks_[static_cast<size_t>(oldIndex)];
  bookmarks_.erase(bookmarks_.begin() + oldIndex);
  if (newIndex > static_cast<int>(bookmarks_.size())) {
    newIndex = static_cast<int>(bookmarks_.size());
  }
  bookmarks_.insert(bookmarks_.begin() + newIndex, moved);
}

void TBookmarkList::Insert(int index, TBookmark *bookmark) {
  DebugAssert(bookmark != nullptr);
  DebugAssert(bookmark->owner_ == nullptr);
  DebugAssert(!bookmark->Name().IsEmpty());
  if (index < 0 || index > Count()) {
    throw std::out_of_range("TBookmarkList::Insert index is out of range");
  }
  if (KeyIndex(bookmark->Key()) >= 0) {
    throw Exception(UnicodeString(L"Duplicate bookmark: ") + bookmark->Name());
  }
  modified_ = true;
  bookmark->owner_ = this;
  bookmarks_.insert(bookmarks_.begin() + index, bookmark);
}

void TBookmarkList::Delete(TBookmark *bookmark) {
  DebugAssert(bookmark != nullptr);
  DebugAssert(bookmark->owner_ == this);
  int index = IndexOf(bookmark);
  DebugAssert(index >= 0);
  modified_ = true;
  bookmark->owner_ = nullptr;
  bookmarks_.erase(bookmarks_.begin() + index);
  delete bookmark;
}

int TBookmarkList::IndexOf(TBookmark *bookmark) const {
  for (size_t index = 0; index < bookmarks_.size(); ++index) {
    if (bookmarks_[index] == bookmark) {
      return static_cast<int>(index);
    }
  }
  return -1;
}

int TBookmarkList::KeyIndex(const UnicodeString &key) const {
  for (size_t index = 0; index < bookmarks_.size(); ++index) {
    if (SameText(bookmarks_[index]->Key(), key)) {
      return static_cast<int>(index);
    }
  }
  return -1;
}

void TBookmarkList::KeyChanged(int index) {
  DebugAssert(index >= 0 && index < Count());
  TBookmark *bookmark = bookmarks_[static_cast<size_t>(index)];
  for (size_t i = 0; i < bookmarks_.size(); ++i) {
    if (static_cast<int>(i) != index && SameText(bookmarks_[i]->Key(), bookmark->Key())) {
      throw Exception(UnicodeString(L"Duplicate bookmark: ") + bookmark->Name());
    }
  }
}

TBookmark *TBookmarkList::FindByName(const UnicodeString &node, const UnicodeString &name) const {
  const UnicodeString key = TBookmark::BookmarkKey(node, name);
  const int index = KeyIndex(key);
  return index >= 0 ? bookmarks_[static_cast<size_t>(index)] : nullptr;
}

TBookmark *TBookmarkList::FindByShortCut(TShortCut shortcut) const {
  for (TBookmark *bookmark : bookmarks_) {
    if (bookmark->ShortCut() == shortcut) {
      return bookmark;
    }
  }
  return nullptr;
}

int TBookmarkList::Count() const { return static_cast<int>(bookmarks_.size()); }
TBookmark *TBookmarkList::Bookmarks(int index) const { return bookmarks_.at(static_cast<size_t>(index)); }

bool TBookmarkList::NodeOpened(UnicodeString index) const {
  return FindString(openedNodes_, index) >= 0;
}

void TBookmarkList::SetNodeOpened(UnicodeString index, bool value) {
  const int existing = FindString(openedNodes_, index);
  if ((existing >= 0) != value) {
    if (value) {
      openedNodes_.push_back(std::move(index));
    } else {
      openedNodes_.erase(openedNodes_.begin() + existing);
    }
    modified_ = true;
  }
}

void TBookmarkList::ShortCuts(TShortCuts &shortcuts) const {
  for (TBookmark *bookmark : bookmarks_) {
    if (bookmark->ShortCut() != 0) {
      shortcuts.Add(bookmark->ShortCut());
    }
  }
}

bool TBookmarkList::Modified() const { return modified_; }
void TBookmarkList::SetModified(bool value) { modified_ = value; }

TBookmark::TBookmark() = default;

void TBookmark::Assign(TPersistent *source) {
  auto *sourceBookmark = dynamic_cast<TBookmark *>(source);
  if (sourceBookmark == nullptr) {
    return;
  }
  SetName(sourceBookmark->Name());
  SetLocal(sourceBookmark->Local());
  SetRemote(sourceBookmark->Remote());
  SetNode(sourceBookmark->Node());
  SetShortCut(sourceBookmark->ShortCut());
}

const UnicodeString &TBookmark::Name() const { return name_; }
const UnicodeString &TBookmark::Local() const { return local_; }
const UnicodeString &TBookmark::Remote() const { return remote_; }
const UnicodeString &TBookmark::Node() const { return node_; }
TShortCut TBookmark::ShortCut() const { return shortcut_; }

void TBookmark::SetName(UnicodeString value) {
  if (name_ != value) {
    int oldIndex = owner_ ? owner_->IndexOf(this) : -1;
    UnicodeString oldName = name_;
    name_ = std::move(value);
    try {
      Modify(oldIndex);
    } catch (...) {
      name_ = oldName;
      throw;
    }
  }
}

void TBookmark::SetLocal(UnicodeString value) {
  if (local_ != value) {
    local_ = std::move(value);
    Modify(-1);
  }
}

void TBookmark::SetRemote(UnicodeString value) {
  if (remote_ != value) {
    remote_ = std::move(value);
    Modify(-1);
  }
}

void TBookmark::SetNode(UnicodeString value) {
  if (node_ != value) {
    int oldIndex = owner_ ? owner_->IndexOf(this) : -1;
    node_ = std::move(value);
    Modify(oldIndex);
  }
}

void TBookmark::SetShortCut(TShortCut value) {
  if (shortcut_ != value) {
    shortcut_ = value;
    Modify(-1);
  }
}

void TBookmark::Modify(int oldIndex) {
  if (owner_ != nullptr) {
    owner_->modified_ = true;
    if (oldIndex >= 0) {
      owner_->KeyChanged(oldIndex);
    }
  }
}

UnicodeString TBookmark::BookmarkKey(const UnicodeString &node, const UnicodeString &name) {
  return node + UnicodeString(L"\1") + name;
}

UnicodeString TBookmark::Key() const { return BookmarkKey(Node(), Name()); }

UnicodeString TBookmark::GetSideDirectory(TOperationSide side) const {
  return side == osLocal ? Local() : Remote();
}

} // namespace linscp
