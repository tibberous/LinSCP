#pragma once

#include "linscp/Compat.h"
#include "linscp/TransferTypes.h"

#include <vector>

namespace linscp {

using TShortCut = int;

class TShortCuts {
public:
  void Add(TShortCut value);
  int Count() const;
  TShortCut At(int index) const;
  bool Contains(TShortCut value) const;

private:
  std::vector<TShortCut> values_;
};

class THierarchicalStorage;
class TBookmarkList;

class TBookmarks : public TObject {
public:
  TBookmarks();
  ~TBookmarks() override;

  void Load(THierarchicalStorage *storage);
  void Save(THierarchicalStorage *storage, bool all);
  void ModifyAll(bool modify);
  void Clear();

  TBookmarkList *GetBookmarks(UnicodeString index) const;
  void SetBookmarks(UnicodeString index, TBookmarkList *value);
  TBookmarkList *GetSharedBookmarks() const;
  void SetSharedBookmarks(TBookmarkList *value);
  int Count() const;

private:
  struct Entry {
    UnicodeString key;
    TBookmarkList *list = nullptr;
  };

  std::vector<Entry> bookmarkLists_;
  UnicodeString sharedKey_;

  int IndexOf(const UnicodeString &index) const;
};

class TBookmark;

class TBookmarkList : public TPersistent {
  friend class TBookmark;
  friend class TBookmarks;

public:
  TBookmarkList();
  ~TBookmarkList() override;

  void Clear();
  void Add(TBookmark *bookmark);
  void Insert(int index, TBookmark *bookmark);
  void InsertBefore(TBookmark *beforeBookmark, TBookmark *bookmark);
  void MoveTo(TBookmark *toBookmark, TBookmark *bookmark, bool before);
  void Delete(TBookmark *bookmark);
  TBookmark *FindByName(const UnicodeString &node, const UnicodeString &name) const;
  TBookmark *FindByShortCut(TShortCut shortcut) const;
  void Assign(TPersistent *source);
  void LoadOptions(THierarchicalStorage *storage);
  void SaveOptions(THierarchicalStorage *storage) const;
  void ShortCuts(TShortCuts &shortcuts) const;

  int Count() const;
  TBookmark *Bookmarks(int index) const;
  bool NodeOpened(UnicodeString index) const;
  void SetNodeOpened(UnicodeString index, bool value);
  bool Modified() const;
  void SetModified(bool value);

protected:
  int IndexOf(TBookmark *bookmark) const;
  void KeyChanged(int index);

private:
  std::vector<TBookmark *> bookmarks_;
  std::vector<UnicodeString> openedNodes_;
  bool modified_ = false;

  int KeyIndex(const UnicodeString &key) const;
};

class TBookmark : public TPersistent {
  friend class TBookmarkList;

public:
  TBookmark();
  ~TBookmark() override = default;

  void Assign(TPersistent *source);
  UnicodeString GetSideDirectory(TOperationSide side) const;

  const UnicodeString &Name() const;
  void SetName(UnicodeString value);
  const UnicodeString &Local() const;
  void SetLocal(UnicodeString value);
  const UnicodeString &Remote() const;
  void SetRemote(UnicodeString value);
  const UnicodeString &Node() const;
  void SetNode(UnicodeString value);
  TShortCut ShortCut() const;
  void SetShortCut(TShortCut value);
  UnicodeString Key() const;

  static UnicodeString BookmarkKey(const UnicodeString &node, const UnicodeString &name);

private:
  UnicodeString name_;
  UnicodeString local_;
  UnicodeString remote_;
  UnicodeString node_;
  TShortCut shortcut_ = 0;
  TBookmarkList *owner_ = nullptr;

  void Modify(int oldIndex);
};

} // namespace linscp
