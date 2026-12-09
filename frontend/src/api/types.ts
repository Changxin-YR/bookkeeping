export type TxType = "EXPENSE" | "INCOME" | "REFUND" | "TRANSFER";
export type FlowType = "EXPENSE" | "INCOME";
export type AccountType = "CASH" | "DEBIT_CARD" | "CREDIT_CARD" | "WECHAT" | "ALIPAY" | "OTHER";
export type BudgetStatus = "UNSET" | "NORMAL" | "WARNING" | "OVER";
export type ImportSource = "WECHAT" | "ALIPAY";
export type MatchSource =
  | "MERCHANT_RULE"
  | "KEYWORD_RULE"
  | "PLATFORM_MAP"
  | "REFUND_TRACE"
  | "UNCONFIRMED"
  | "TRANSFER";

export interface ApiErrorEnvelope {
  code: string;
  message: string;
  detail: unknown;
}

export interface UserOut {
  id: number;
  username: string;
}

export interface LoginResponse {
  access_token: string;
  token_type: string;
  expires_in: number;
  expires_at: string;
  user: UserOut;
}

export interface AccountOut {
  id: number;
  name: string;
  account_type: AccountType;
  initial_balance_cents: number;
  current_balance_cents: number;
  is_archived: boolean;
  has_transactions: boolean;
}

export interface AccountListResponse {
  total_balance_cents: number;
  active_balance_cents: number;
  items: AccountOut[];
}

export interface CategoryOut {
  id: number;
  parent_id: number | null;
  level: 1 | 2;
  name: string;
  flow_type: FlowType;
  sort_order: number;
  is_system: boolean;
  is_archived: boolean;
  has_transactions: boolean;
  children: CategoryOut[];
}

export interface CategoryListResponse {
  items: CategoryOut[];
}

export interface TransactionOut {
  id: number;
  tx_type: TxType;
  amount_cents: number;
  account_id: number;
  account_name: string;
  account_is_archived: boolean;
  to_account_id: number | null;
  to_account_name: string | null;
  category_id: number | null;
  category_name: string | null;
  category_is_archived: boolean | null;
  category_l1_id: number | null;
  category_l1_name: string | null;
  occurred_at: string;
  merchant: string;
  note: string;
  source: "MANUAL" | "WECHAT" | "ALIPAY";
  import_batch_id: number | null;
  refund_of_transaction_id: number | null;
}

export interface TransactionListResponse {
  total: number;
  scope_net_expense_cents: number;
  scope_income_cents: number;
  items: TransactionOut[];
}

export interface TransactionPayload {
  tx_type: TxType;
  amount_cents: number;
  account_id: number;
  to_account_id: number | null;
  category_id: number | null;
  occurred_at: string;
  merchant: string;
  note: string;
}

export interface CategoryMonthlyStat {
  category_l1_id: number;
  category_l1_name: string;
  is_archived: boolean;
  gross_expense_cents: number;
  refund_cents: number;
  net_expense_cents: number;
}

export interface MonthlyStatsResponse {
  month: string;
  gross_expense_cents: number;
  refund_cents: number;
  net_expense_cents: number;
  income_cents: number;
  balance_cents: number;
  categories: CategoryMonthlyStat[];
}

export interface TrendPoint {
  month: string;
  gross_expense_cents: number;
  refund_cents: number;
  net_expense_cents: number;
  income_cents: number;
  balance_cents: number;
}

export interface TrendResponse {
  months: TrendPoint[];
}

export interface BudgetItem {
  month: string;
  category_l1_id: number | null;
  category_l1_name: string | null;
  is_archived: boolean;
  budget_cents: number | null;
  spent_cents: number;
  remaining_cents: number | null;
  usage_percent: number | null;
  status: BudgetStatus;
}

export interface BudgetResponse {
  month: string;
  total: BudgetItem;
  categories: BudgetItem[];
}

export interface ImportSummary {
  total_rows: number;
  invalid_rows: number;
  duplicate_rows_hint: number;
  valid_rows: number;
  expense_cents: number;
  income_cents: number;
  refund_cents: number;
  transfer_count: number;
  unconfirmed_count: number;
  collision_count: number;
}

export interface ImportRowOut {
  staging_id: number;
  row_index: number;
  tx_type: TxType;
  amount_cents: number;
  occurred_at: string;
  merchant: string;
  item_desc: string;
  raw_tx_kind: string;
  raw_pay_method: string;
  suggested_account_id: number | null;
  suggested_to_account_id: number | null;
  suggested_category_id: number | null;
  match_source: MatchSource;
  is_duplicate: boolean;
  is_hash_id: boolean;
  id_collision: boolean;
  parent_external_tx_id: string | null;
}

export interface ImportPreviewResponse {
  batch_id: number;
  source: ImportSource;
  filename: string;
  expires_at: string;
  summary: ImportSummary;
  unmapped_pay_methods: string[];
  rows: ImportRowOut[];
}

export interface ImportCommitRowInput {
  staging_id: number;
  include: boolean;
  account_id: number | null;
  to_account_id: number | null;
  category_id: number | null;
  note: string;
  remember_merchant: boolean;
  remember_transfer: boolean;
}

export interface ImportCommitRequest {
  pay_method_mappings: Array<{
    raw_pay_method: string;
    account_id: number;
    remember: boolean;
  }>;
  rows: ImportCommitRowInput[];
}

export interface ImportCommitResponse {
  batch_id: number;
  status: "COMMITTED";
  imported_rows: number;
  skipped_rows: number;
}

export interface ImportBatchOut {
  batch_id: number;
  source: ImportSource;
  filename: string;
  status: "COMMITTED" | "ROLLED_BACK";
  total_rows: number;
  invalid_rows: number;
  imported_rows: number;
  skipped_rows: number;
  expires_at: string;
  created_at: string;
  committed_at: string | null;
  rolled_back_at: string | null;
}

export interface ImportBatchListResponse {
  items: ImportBatchOut[];
}

export interface ImportRollbackResponse {
  batch_id: number;
  status: "ROLLED_BACK";
  deleted_rows: number;
}
