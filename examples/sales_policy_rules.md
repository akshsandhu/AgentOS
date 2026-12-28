# Sales Data Quality Policy

1. Order identifiers must be unique.
2. The amount field must not be empty.
3. Exact duplicate records are prohibited.
4. Transactions with review status require manual investigation.
5. Statistical outliers require business review.

```agentos-rules
{
  "dataset": "sales.csv",
  "rules": [
    {
      "id": "DQ01",
      "type": "unique",
      "column": "order_id"
    },
    {
      "id": "DQ02",
      "type": "not_blank",
      "column": "amount"
    },
    {
      "id": "DQ03",
      "type": "exact_duplicates"
    },
    {
      "id": "RV01",
      "type": "review_equals",
      "column": "status",
      "value": "review"
    },
    {
      "id": "RV02",
      "type": "iqr_review",
      "column": "amount"
    }
  ]
}
```