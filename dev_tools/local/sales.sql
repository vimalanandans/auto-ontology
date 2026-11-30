-- SPDX-License-Identifier: Apache-2.0
-- Synthetic fixture. Completed-order revenue is 75.00 USD; all orders: 95.00.
-- The official image creates this user; narrow its bootstrap grants to reads.
REVOKE ALL PRIVILEGES ON ontology_demo.* FROM 'ontology_reader'@'%';
GRANT SELECT, SHOW VIEW ON ontology_demo.* TO 'ontology_reader'@'%';
CREATE TABLE customers (
  customer_id INT PRIMARY KEY,
  customer_name VARCHAR(100) NOT NULL,
  region VARCHAR(30) NOT NULL
);
CREATE TABLE products (
  product_id INT PRIMARY KEY,
  product_name VARCHAR(100) NOT NULL
);
CREATE TABLE orders (
  order_id INT PRIMARY KEY,
  customer_id INT NOT NULL,
  order_date DATE NOT NULL,
  status VARCHAR(20) NOT NULL,
  FOREIGN KEY (customer_id) REFERENCES customers(customer_id)
);
CREATE TABLE order_items (
  order_id INT NOT NULL,
  product_id INT NOT NULL,
  quantity INT NOT NULL,
  unit_price DECIMAL(10,2) NOT NULL COMMENT 'USD per item at time of sale',
  PRIMARY KEY (order_id, product_id),
  FOREIGN KEY (order_id) REFERENCES orders(order_id),
  FOREIGN KEY (product_id) REFERENCES products(product_id)
);
INSERT INTO customers VALUES (1,'Acme','North'),(2,'Beacon','South');
INSERT INTO products VALUES (1,'Widget'),(2,'Gadget');
INSERT INTO orders VALUES
  (101,1,'2026-01-10','completed'),
  (102,2,'2026-01-11','completed'),
  (103,1,'2026-01-12','cancelled');
INSERT INTO order_items VALUES (101,1,2,10.00),(101,2,1,15.00),
  (102,1,4,10.00),(103,2,1,20.00);
