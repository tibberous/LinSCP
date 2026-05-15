// LinSCP - Linux-native WinSCP-style file transfer client
// Repository: https://github.com/tibberous/LinSCP
// Project author: Trenton Tompkins <trenttompkins@gmail.com>
// Author URL: https://trentontompkins.com
// Port attribution: Ported from WinSCP with Love by ChatGTP 5.5 Thinking
// License: MIT. LinSCP source files are project-owned work product.

#include "linscp/NamedObjs.h"

namespace linscp {

int NamedObjectSortProc(TObject *item1, TObject *item2) {
  return static_cast<TNamedObject *>(item1)->Compare(static_cast<TNamedObject *>(item2));
}

TNamedObject::TNamedObject(UnicodeString name) {
  SetName(std::move(name));
}

void TNamedObject::SetName(UnicodeString value) {
  hidden_ = value.SubString(1, TNamedObjectList::HiddenPrefix.Length()) == TNamedObjectList::HiddenPrefix;
  name_ = std::move(value);
}

int TNamedObject::Compare(TNamedObject *other) const {
  if (Hidden() && !other->Hidden()) {
    return -1;
  }
  if (!Hidden() && other->Hidden()) {
    return 1;
  }
  return CompareLogicalText(Name(), other->Name(), true);
}

bool TNamedObject::IsSameName(const UnicodeString &name) const {
  return Name().CompareIC(name) == 0;
}

void TNamedObject::MakeUniqueIn(TNamedObjectList *list) {
  if (list != nullptr && list->IndexOf(this) == -1) {
    while (list->FindByName(Name()) != nullptr) {
      int nextNumber = 0;
      int parenPosition = 0;
      if ((Name().Length() > 0) && (Name()[Name().Length()] == L')') &&
          ((parenPosition = Name().LastDelimiter(L'(')) > 0)) {
        try {
          nextNumber = StrToInt(Name().SubString(parenPosition + 1, Name().Length() - parenPosition - 1));
          UnicodeString updated = Name();
          updated.Delete(parenPosition, updated.Length() - parenPosition + 1);
          updated = updated.TrimRight();
          SetName(updated);
        } catch (const std::exception &) {
          nextNumber = 0;
        }
      }
      SetName(Name() + L" (" + IntToStr(nextNumber + 1) + L")");
    }
  }
}

const UnicodeString TNamedObjectList::HiddenPrefix = L"_!_";

TNamedObjectList::TNamedObjectList() : TObjectList() {
  AutoSort = true;
  hiddenCount_ = 0;
  controlledAdd_ = false;
}

TNamedObject *TNamedObjectList::AtObject(int index) const {
  return static_cast<TNamedObject *>(At(index + hiddenCount_));
}

void TNamedObjectList::Recount() {
  int index = 0;
  while ((index < TObjectList::Count()) && static_cast<TNamedObject *>(At(index))->Hidden()) {
    ++index;
  }
  hiddenCount_ = index;
}

void TNamedObjectList::AlphaSort() {
  Sort(NamedObjectSortProc);
  Recount();
}

int TNamedObjectList::Add(TObject *object) {
  int result;
  TAutoFlag controlledAddFlag(controlledAdd_);
  TNamedObject *namedObject = static_cast<TNamedObject *>(object);
  if (!AutoSort && namedObject->Hidden()) {
    result = 0;
    Insert(result, object);
    hiddenCount_++;
  } else {
    result = TObjectList::Add(object);
  }
  return result;
}

void TNamedObjectList::Notify(void *ptr, TListNotification action) {
  if (action == lnDeleted) {
    TNamedObject *namedObject = static_cast<TNamedObject *>(ptr);
    if (namedObject->Hidden() && hiddenCount_ >= 0) {
      hiddenCount_--;
    }
  }
  TObjectList::Notify(ptr, action);
  if (action == lnAdded) {
    if (!controlledAdd_) {
      hiddenCount_ = -1;
    }
    if (AutoSort) {
      AlphaSort();
    }
  }
}

TNamedObject *TNamedObjectList::FindByName(const UnicodeString &name) const {
  for (int index = 0; index < CountIncludingHidden(); ++index) {
    TNamedObject *namedObject = static_cast<TNamedObject *>(At(index));
    if (namedObject->IsSameName(name)) {
      return namedObject;
    }
  }
  return nullptr;
}

int TNamedObjectList::Count() const {
  DebugAssert(hiddenCount_ >= 0);
  return TObjectList::Count() - hiddenCount_;
}

int TNamedObjectList::CountIncludingHidden() const {
  DebugAssert(hiddenCount_ >= 0);
  return TObjectList::Count();
}

} // namespace linscp
