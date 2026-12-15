-- SQLite。输入 customers，每位随机入组顾客一行，包含未访问和未购买记录。
-- 通过同一历史渠道下的未发信顾客估计自然消费，每千封折算用于同量比较。
WITH channel_metrics AS (
    SELECT channel, segment, COUNT(*) AS customers_n,
           AVG(conversion) AS buyer_rate, SUM(spend) AS sales,
           AVG(spend) AS arpu
    FROM customers
    GROUP BY channel, segment
), per_thousand AS (
    SELECT t.channel, t.segment, t.customers_n AS n_email,
           c.customers_n AS n_control, t.sales,
           1000 * (t.buyer_rate - c.buyer_rate) AS extra_buyers,
           1000 * (t.arpu - c.arpu) AS extra_sales
    FROM channel_metrics AS t
    JOIN channel_metrics AS c
      ON t.channel = c.channel AND c.segment = 'No E-Mail'
    WHERE t.segment IN ('Mens E-Mail', 'Womens E-Mail')
)
SELECT segment, channel, n_email, n_control, ROUND(sales, 2) AS sales_usd,
       DENSE_RANK() OVER (PARTITION BY segment ORDER BY sales DESC) AS sales_rank,
       ROUND(extra_buyers, 2) AS extra_buyers_1k,
       ROUND(extra_sales, 2) AS extra_sales_usd_1k,
       DENSE_RANK() OVER (PARTITION BY segment ORDER BY extra_sales DESC) AS lift_rank
FROM per_thousand
ORDER BY segment, lift_rank;
