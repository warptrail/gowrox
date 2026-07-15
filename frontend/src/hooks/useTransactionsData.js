import { keepPreviousData, useQuery } from '@tanstack/react-query';
import { countTransactions, listTransactions } from '../api/transactions';

export function useTransactionsData({ filters, paging, sorting }) {
  const listQueryKey = ['transactions', 'list', filters, paging, sorting];
  const countQueryKey = ['transactions', 'count', filters];

  const listQuery = useQuery({
    queryKey: listQueryKey,
    queryFn: ({ signal }) =>
      listTransactions({
        filters,
        limit: paging.limit,
        offset: paging.offset,
        sortBy: sorting.sortBy,
        sortDir: sorting.sortDir,
        signal,
      }),
    placeholderData: keepPreviousData,
  });

  const countQuery = useQuery({
    queryKey: countQueryKey,
    queryFn: ({ signal }) => countTransactions({ filters, signal }),
    placeholderData: keepPreviousData,
  });

  return {
    listQuery,
    countQuery,
    listQueryKey,
    countQueryKey,
  };
}
