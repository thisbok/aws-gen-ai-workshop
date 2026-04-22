# Text2SQL 예시 쿼리

## 데이터베이스 스키마

Aurora PostgreSQL에 5개 테이블이 있습니다:

| 테이블 | 설명 | 주요 컬럼 |
|--------|------|-----------|
| `members` | 회원정보 | name, email, grade(STANDARD/GOLD/VIP), points |
| `products` | 상품정보 | name, category, price, stock |
| `orders` | 주문정보 | member_id, order_date, total_amount, status, payment_method |
| `order_items` | 주문상세 | order_id, product_id, quantity, unit_price |
| `sales_monthly` | 월별매출 | year_month, total_sales, order_count, new_members |

## 예시 쿼리

### 회원 분석
```
"전체 회원 목록을 보여줘"
"VIP 회원은 누구야?"
"등급별 회원 수를 알려줘"
"포인트가 가장 높은 회원 top 3"
"GOLD 회원의 평균 포인트는?"
```

### 상품 분석
```
"전체 상품 목록을 보여줘"
"카테고리별 상품 수는?"
"가장 비싼 상품 5개"
"재고가 50개 미만인 상품"
"전자기기 카테고리 상품 목록"
```

### 주문/매출 분석
```
"회원별 총 주문 금액을 보여줘"
"VIP 회원의 총 주문 금액은?"
"주문 건수가 가장 많은 회원은?"
"결제 수단별 매출 비중"
"취소된 주문 목록"
```

### 복합 분석 (JOIN)
```
"VIP 회원의 카테고리별 매출"
"가장 많이 팔린 상품 top 5"
"회원 등급별 평균 주문 금액"
"전자기기를 구매한 회원 목록"
"카테고리별 매출 순위를 보여줘"
```

### 시계열 분석
```
"최근 3개월 매출 추이"
"월별 신규 회원 수 추이"
"2025년 1분기 총 매출은?"
"주문 건수가 가장 많았던 달은?"
"월별 매출과 주문 건수를 함께 보여줘"
```

## 동작 방식

1. 사용자가 자연어로 질문
2. 오케스트레이터가 DATA QUERY로 분류
3. Text2SQL Agent로 라우팅
4. Claude Sonnet이 자연어를 SQL로 변환
5. Aurora PostgreSQL에서 쿼리 실행
6. 결과를 사용자에게 반환

## 기술 스택

- **Aurora Serverless v2** — PostgreSQL 16
- **SQLAlchemy** — DB 엔진 추상화 (PostgreSQL/MySQL/Oracle 교체 가능)
- **Amazon Bedrock** — Claude Sonnet for NL→SQL
- **Secrets Manager** — DB 자격증명 관리
- **SSM Parameter Store** — DB 연결 정보 관리
