import { useMemo, useState } from 'react';
import styled from 'styled-components';

const Shell = styled.div`
  position: relative;
  display: grid;
  gap: 5px;
  min-width: 0;
`;

const Label = styled.label`
  font-size: 11px;
  color: ${({ theme }) => theme.colors.textMuted};
`;

const CurrentCategory = styled.div`
  width: 100%;
  border-radius: ${({ theme }) => theme.radius.sm};
  border: 1px solid ${({ theme }) => theme.colors.border};
  background:
    linear-gradient(135deg, rgba(45, 212, 191, 0.08), transparent 52%),
    ${({ theme }) => theme.colors.backgroundElevated};
  color: ${({ theme }) => theme.colors.textPrimary};
  padding: 7px 9px;
  min-height: 40px;
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 4px;
  align-items: center;
  text-align: left;
`;

const TriggerText = styled.span`
  min-width: 0;
  display: -webkit-box;
  overflow: hidden;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow-wrap: anywhere;
  font-size: clamp(11px, 0.85vw, 12px);
  font-weight: 700;
`;

const TriggerMeta = styled.span`
  color: ${({ theme }) => theme.colors.textMuted};
  font-size: 10px;
  line-height: 1.1;
`;

const Menu = styled.div`
  position: relative;
  z-index: 20;
  width: 100%;
  margin-top: 2px;
  min-height: 0;
  border: 1px solid ${({ theme }) => theme.colors.border};
  border-radius: ${({ theme }) => theme.radius.md};
  background: rgba(10, 14, 21, 0.98);
  overflow: hidden;
`;

const SearchBar = styled.div`
  display: grid;
  gap: 5px;
  padding: 8px;
  border-bottom: 1px solid ${({ theme }) => theme.colors.borderSoft};
`;

const SearchInput = styled.input`
  width: 100%;
  min-width: 0;
  border: 1px solid ${({ theme }) => theme.colors.border};
  border-radius: ${({ theme }) => theme.radius.sm};
  background: rgba(9, 11, 16, 0.72);
  color: ${({ theme }) => theme.colors.textPrimary};
  padding: 8px 9px;
  font-size: 12px;
  font-weight: 700;
  outline: none;

  &::placeholder {
    color: ${({ theme }) => theme.colors.textMuted};
  }

  &:focus {
    border-color: ${({ theme }) => theme.colors.accent};
    box-shadow: 0 0 0 1px rgba(45, 212, 191, 0.22);
  }

  &:disabled {
    cursor: not-allowed;
    opacity: 0.55;
  }
`;

const MenuGrid = styled.div`
  display: grid;
  grid-template-columns: minmax(190px, 0.72fr) minmax(0, 1.28fr);
  height: clamp(280px, 42vh, 420px);
  min-height: 0;

  @media (max-width: 1100px) {
    grid-template-columns: 1fr;
    grid-template-rows: minmax(120px, 0.42fr) minmax(180px, 0.58fr);
    height: clamp(340px, 52vh, 520px);
  }
`;

const GroupRail = styled.div`
  min-height: 0;
  border-right: 1px solid ${({ theme }) => theme.colors.borderSoft};
  padding: 8px;
  overflow-y: auto;
  -webkit-overflow-scrolling: touch;

  @media (max-width: 1100px) {
    border-right: none;
    border-bottom: 1px solid ${({ theme }) => theme.colors.borderSoft};
  }
`;

const CategoryPane = styled.div`
  min-height: 0;
  padding: 8px;
  overflow-y: auto;
  -webkit-overflow-scrolling: touch;
`;

const GroupButton = styled.button`
  width: 100%;
  border: 1px solid ${({ $active, theme }) => ($active ? theme.colors.accent : 'transparent')};
  border-radius: ${({ theme }) => theme.radius.sm};
  background: ${({ $active }) =>
    $active ? 'rgba(45, 212, 191, 0.14)' : 'transparent'};
  color: ${({ $active, theme }) => ($active ? theme.colors.textPrimary : theme.colors.textMuted)};
  padding: 8px;
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  gap: 8px;
  align-items: center;
  text-align: left;
  cursor: pointer;

  &:hover,
  &:focus {
    outline: none;
    color: ${({ theme }) => theme.colors.textPrimary};
    background: rgba(16, 20, 29, 0.9);
  }
`;

const GroupName = styled.span`
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 12px;
  font-weight: 700;
`;

const Count = styled.span`
  color: ${({ theme }) => theme.colors.textMuted};
  font-size: 10px;
`;

const CategoryList = styled.div`
  display: grid;
  gap: 6px;
`;

const CategoryButton = styled.button`
  border: 1px solid ${({ $selected, theme }) =>
    $selected ? theme.colors.accent : theme.colors.borderSoft};
  border-radius: ${({ theme }) => theme.radius.sm};
  background: ${({ $selected, theme }) =>
    $selected ? theme.colors.accentMuted : 'rgba(16, 20, 29, 0.68)'};
  color: ${({ theme }) => theme.colors.textPrimary};
  padding: 8px 9px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  text-align: left;
  cursor: pointer;

  &:hover,
  &:focus {
    outline: none;
    border-color: ${({ theme }) => theme.colors.accent};
    background: rgba(20, 73, 67, 0.72);
  }
`;

const CategoryName = styled.span`
  min-width: 0;
  font-size: 12px;
  font-weight: 700;
`;

const CategoryPath = styled(CategoryName)`
  display: grid;
  gap: 2px;
`;

const CategoryGroup = styled.span`
  color: ${({ theme }) => theme.colors.textMuted};
  font-size: 10px;
  font-weight: 700;
`;

const TransferBadge = styled.span`
  border: 1px solid rgba(125, 211, 252, 0.42);
  border-radius: 999px;
  color: #7dd3fc;
  padding: 2px 6px;
  font-size: 9px;
  text-transform: uppercase;
`;

const Empty = styled.div`
  border: 1px dashed ${({ theme }) => theme.colors.border};
  border-radius: ${({ theme }) => theme.radius.sm};
  color: ${({ theme }) => theme.colors.textMuted};
  padding: 12px;
  font-size: 12px;
`;

function flattenGroups(groups) {
  return groups.flatMap((group) =>
    group.categories.map((category) => ({
      ...category,
      group_id: group.group_id,
      group_name: group.group_name,
    })),
  );
}

function findCategory(groups, categoryId) {
  if (!categoryId) {
    return null;
  }

  return flattenGroups(groups).find((category) => category.category_id === categoryId) || null;
}

function normalizeSearch(value) {
  return value.trim().toLocaleLowerCase();
}

function QuickCategorySearch({ value, onChange, disabled }) {
  return (
    <SearchBar>
      <Label htmlFor="category-quick-search">Quick search</Label>
      <SearchInput
        id="category-quick-search"
        type="search"
        value={value}
        onChange={(event) => onChange(event.target.value)}
        placeholder="Find category"
        disabled={disabled}
        autoComplete="off"
      />
    </SearchBar>
  );
}

export function CategoryPicker({
  groups = [],
  selectedCategoryId,
  currentCategoryId,
  onSelectCategory,
  label = 'Category',
  placeholder = 'Select category',
  disabled = false,
}) {
  const [activeGroupIdOverride, setActiveGroupIdOverride] = useState(null);
  const [categorySearch, setCategorySearch] = useState('');

  const selectedCategory = useMemo(
    () => findCategory(groups, selectedCategoryId),
    [groups, selectedCategoryId],
  );
  const currentCategory = useMemo(
    () => findCategory(groups, currentCategoryId),
    [groups, currentCategoryId],
  );
  const displayCategory = selectedCategory || currentCategory;
  const activeGroupId =
    activeGroupIdOverride || displayCategory?.group_id || groups[0]?.group_id || null;
  const activeGroup = groups.find((group) => group.group_id === activeGroupId) || groups[0] || null;
  const normalizedCategorySearch = normalizeSearch(categorySearch);
  const isSearching = normalizedCategorySearch.length > 0;
  const matchingCategories = useMemo(() => {
    if (!normalizedCategorySearch) {
      return [];
    }

    return flattenGroups(groups)
      .filter((category) => {
        const categoryName = category.category_name.toLocaleLowerCase();
        const categoryPath = `${category.group_name} / ${category.category_name}`.toLocaleLowerCase();

        return (
          categoryName.includes(normalizedCategorySearch) ||
          categoryPath.includes(normalizedCategorySearch)
        );
      })
      .sort((left, right) =>
        `${left.group_name} ${left.category_name}`.localeCompare(
          `${right.group_name} ${right.category_name}`,
          undefined,
          { sensitivity: 'base' },
        ));
  }, [groups, normalizedCategorySearch]);
  const sortedActiveCategories = useMemo(
    () => [...(activeGroup?.categories || [])].sort((left, right) =>
      left.category_name.localeCompare(right.category_name, undefined, { sensitivity: 'base' })),
    [activeGroup],
  );

  const displayText = displayCategory
    ? `${displayCategory.group_name} / ${displayCategory.category_name}`
    : placeholder;

  return (
    <Shell>
      <Label>{label}</Label>
      <CurrentCategory aria-label="Current category">
        <TriggerText>{displayText}</TriggerText>
        <TriggerMeta>
          {selectedCategory ? 'Pending' : displayCategory ? 'Current' : 'Choose a category below'}
        </TriggerMeta>
      </CurrentCategory>

      {groups.length > 0 ? (
        <Menu aria-label="Category picker">
          <QuickCategorySearch
            value={categorySearch}
            onChange={setCategorySearch}
            disabled={disabled}
          />
          <MenuGrid>
            <GroupRail>
              {groups.map((group) => (
                <GroupButton
                  key={group.group_id}
                  type="button"
                  $active={group.group_id === activeGroup?.group_id}
                  onClick={() => setActiveGroupIdOverride(group.group_id)}
                >
                  <GroupName>{group.group_name}</GroupName>
                  <Count>{group.categories.length}</Count>
                </GroupButton>
              ))}
            </GroupRail>

            <CategoryPane>
              {isSearching ? (
                matchingCategories.length > 0 ? (
                  <CategoryList>
                    {matchingCategories.map((category) => (
                      <CategoryButton
                        key={category.category_id}
                        type="button"
                        $selected={category.category_id === displayCategory?.category_id}
                        onClick={() => {
                          if (disabled) {
                            return;
                          }
                          onSelectCategory(category.category_id);
                          setActiveGroupIdOverride(category.group_id);
                        }}
                      >
                        <CategoryPath>
                          <CategoryName>{category.category_name}</CategoryName>
                          <CategoryGroup>{category.group_name}</CategoryGroup>
                        </CategoryPath>
                        {category.is_transfer ? <TransferBadge>transfer</TransferBadge> : null}
                      </CategoryButton>
                    ))}
                  </CategoryList>
                ) : (
                  <Empty>No option.</Empty>
                )
              ) : activeGroup ? (
                <CategoryList>
                  {sortedActiveCategories.map((category) => (
                    <CategoryButton
                      key={category.category_id}
                      type="button"
                      $selected={category.category_id === displayCategory?.category_id}
                      onClick={() => {
                        if (disabled) {
                          return;
                        }
                        onSelectCategory(category.category_id);
                        setActiveGroupIdOverride(activeGroup.group_id);
                      }}
                    >
                      <CategoryName>{category.category_name}</CategoryName>
                      {category.is_transfer ? <TransferBadge>transfer</TransferBadge> : null}
                    </CategoryButton>
                  ))}
                </CategoryList>
              ) : (
                <Empty>No categories available.</Empty>
              )}
            </CategoryPane>
          </MenuGrid>
        </Menu>
      ) : null}
    </Shell>
  );
}
