#pragma once

#include "linscp/Compat.h"

namespace linscp {

class TNamedObjectList;

class TNamedObject : public TPersistent {
public:
  TNamedObject() = default;
  explicit TNamedObject(UnicodeString name);

  const UnicodeString &Name() const { return name_; }
  void SetName(UnicodeString value);
  bool Hidden() const { return hidden_; }

  bool IsSameName(const UnicodeString &name) const;
  virtual int Compare(TNamedObject *other) const;
  void MakeUniqueIn(TNamedObjectList *list);

private:
  UnicodeString name_;
  bool hidden_ = false;
};

class TNamedObjectList : public TObjectList {
public:
  static const UnicodeString HiddenPrefix;

  bool AutoSort = true;

  TNamedObjectList();

  void AlphaSort();
  int Add(TObject *object) override;
  TNamedObject *AtObject(int index) const;
  TNamedObject *FindByName(const UnicodeString &name) const;

  int Count() const;
  int CountIncludingHidden() const;

protected:
  void Notify(void *ptr, TListNotification action) override;

private:
  int hiddenCount_ = 0;
  bool controlledAdd_ = false;

  void Recount();
};

int NamedObjectSortProc(TObject *item1, TObject *item2);

} // namespace linscp
