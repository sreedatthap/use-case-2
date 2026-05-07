--
-- PostgreSQL database dump
--

\restrict Go7figr0YVQSzTJRp0OVj4d88rJYqJ2fyYU5bGd4kLaPpKWC5w7LEImGBvsrQeY

-- Dumped from database version 18.1
-- Dumped by pg_dump version 18.1

SET statement_timeout = 0;
SET lock_timeout = 0;
SET idle_in_transaction_session_timeout = 0;
SET transaction_timeout = 0;
SET client_encoding = 'UTF8';
SET standard_conforming_strings = on;
SELECT pg_catalog.set_config('search_path', '', false);
SET check_function_bodies = false;
SET xmloption = content;
SET client_min_messages = warning;
SET row_security = off;

SET default_tablespace = '';

SET default_table_access_method = heap;

--
-- Name: payment_replies; Type: TABLE; Schema: public; Owner: agent
--

CREATE TABLE public.payment_replies (
    id integer NOT NULL,
    transaction_id text,
    retailer_id text NOT NULL,
    distributor_id text NOT NULL,
    reply_received_at timestamp with time zone NOT NULL,
    promised_payment_date date,
    promised_days integer,
    amount_confirmed numeric(12,2),
    raw_reply text,
    remarks jsonb,
    parse_source text,
    created_at timestamp with time zone DEFAULT now()
);


ALTER TABLE public.payment_replies OWNER TO agent;

--
-- Name: payment_replies_id_seq; Type: SEQUENCE; Schema: public; Owner: agent
--

CREATE SEQUENCE public.payment_replies_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.payment_replies_id_seq OWNER TO agent;

--
-- Name: payment_replies_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: agent
--

ALTER SEQUENCE public.payment_replies_id_seq OWNED BY public.payment_replies.id;


--
-- Name: transactions; Type: TABLE; Schema: public; Owner: agent
--

CREATE TABLE public.transactions (
    id integer NOT NULL,
    distributor_id text NOT NULL,
    retailer_id text NOT NULL,
    sku_name text,
    product_category_snapshot text,
    secondary_transaction_id text NOT NULL,
    transaction_date date NOT NULL,
    secondary_gross_value numeric(12,2),
    secondary_tax_amount numeric(12,2),
    secondary_net_value numeric(12,2),
    reminder_sent_at timestamp with time zone,
    reminder_count integer DEFAULT 0,
    created_at timestamp with time zone DEFAULT now(),
    escalation_sent_at timestamp with time zone,
    warning_sent_at timestamp with time zone
);


ALTER TABLE public.transactions OWNER TO agent;

--
-- Name: transactions_id_seq; Type: SEQUENCE; Schema: public; Owner: agent
--

CREATE SEQUENCE public.transactions_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.transactions_id_seq OWNER TO agent;

--
-- Name: transactions_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: agent
--

ALTER SEQUENCE public.transactions_id_seq OWNED BY public.transactions.id;


--
-- Name: payment_replies id; Type: DEFAULT; Schema: public; Owner: agent
--

ALTER TABLE ONLY public.payment_replies ALTER COLUMN id SET DEFAULT nextval('public.payment_replies_id_seq'::regclass);


--
-- Name: transactions id; Type: DEFAULT; Schema: public; Owner: agent
--

ALTER TABLE ONLY public.transactions ALTER COLUMN id SET DEFAULT nextval('public.transactions_id_seq'::regclass);


--
-- Data for Name: payment_replies; Type: TABLE DATA; Schema: public; Owner: agent
--

COPY public.payment_replies (id, transaction_id, retailer_id, distributor_id, reply_received_at, promised_payment_date, promised_days, amount_confirmed, raw_reply, remarks, parse_source, created_at) FROM stdin;
\.


--
-- Data for Name: transactions; Type: TABLE DATA; Schema: public; Owner: agent
--

COPY public.transactions (id, distributor_id, retailer_id, sku_name, product_category_snapshot, secondary_transaction_id, transaction_date, secondary_gross_value, secondary_tax_amount, secondary_net_value, reminder_sent_at, reminder_count, created_at, escalation_sent_at, warning_sent_at) FROM stdin;
\.


--
-- Name: payment_replies_id_seq; Type: SEQUENCE SET; Schema: public; Owner: agent
--

SELECT pg_catalog.setval('public.payment_replies_id_seq', 1, false);


--
-- Name: transactions_id_seq; Type: SEQUENCE SET; Schema: public; Owner: agent
--

SELECT pg_catalog.setval('public.transactions_id_seq', 1, false);


--
-- Name: payment_replies payment_replies_pkey; Type: CONSTRAINT; Schema: public; Owner: agent
--

ALTER TABLE ONLY public.payment_replies
    ADD CONSTRAINT payment_replies_pkey PRIMARY KEY (id);


--
-- Name: transactions transactions_pkey; Type: CONSTRAINT; Schema: public; Owner: agent
--

ALTER TABLE ONLY public.transactions
    ADD CONSTRAINT transactions_pkey PRIMARY KEY (id);


--
-- Name: transactions transactions_secondary_transaction_id_key; Type: CONSTRAINT; Schema: public; Owner: agent
--

ALTER TABLE ONLY public.transactions
    ADD CONSTRAINT transactions_secondary_transaction_id_key UNIQUE (secondary_transaction_id);


--
-- Name: idx_payment_replies_promised_date; Type: INDEX; Schema: public; Owner: agent
--

CREATE INDEX idx_payment_replies_promised_date ON public.payment_replies USING btree (promised_payment_date);


--
-- Name: idx_payment_replies_received_at; Type: INDEX; Schema: public; Owner: agent
--

CREATE INDEX idx_payment_replies_received_at ON public.payment_replies USING btree (reply_received_at);


--
-- Name: idx_payment_replies_transaction_id; Type: INDEX; Schema: public; Owner: agent
--

CREATE INDEX idx_payment_replies_transaction_id ON public.payment_replies USING btree (transaction_id);


--
-- Name: idx_reply_txn; Type: INDEX; Schema: public; Owner: agent
--

CREATE INDEX idx_reply_txn ON public.payment_replies USING btree (transaction_id);


--
-- Name: idx_transactions_dist_date; Type: INDEX; Schema: public; Owner: agent
--

CREATE INDEX idx_transactions_dist_date ON public.transactions USING btree (distributor_id, transaction_date);


--
-- Name: idx_transactions_dist_reminder; Type: INDEX; Schema: public; Owner: agent
--

CREATE INDEX idx_transactions_dist_reminder ON public.transactions USING btree (distributor_id, reminder_sent_at);


--
-- Name: idx_transactions_distributor_id; Type: INDEX; Schema: public; Owner: agent
--

CREATE INDEX idx_transactions_distributor_id ON public.transactions USING btree (distributor_id);


--
-- Name: idx_transactions_escalation_sent; Type: INDEX; Schema: public; Owner: agent
--

CREATE INDEX idx_transactions_escalation_sent ON public.transactions USING btree (escalation_sent_at);


--
-- Name: idx_transactions_reminder_sent; Type: INDEX; Schema: public; Owner: agent
--

CREATE INDEX idx_transactions_reminder_sent ON public.transactions USING btree (reminder_sent_at);


--
-- Name: idx_transactions_retailer_id; Type: INDEX; Schema: public; Owner: agent
--

CREATE INDEX idx_transactions_retailer_id ON public.transactions USING btree (retailer_id);


--
-- Name: idx_transactions_secondary_id; Type: INDEX; Schema: public; Owner: agent
--

CREATE INDEX idx_transactions_secondary_id ON public.transactions USING btree (secondary_transaction_id);


--
-- Name: idx_transactions_transaction_date; Type: INDEX; Schema: public; Owner: agent
--

CREATE INDEX idx_transactions_transaction_date ON public.transactions USING btree (transaction_date);


--
-- Name: idx_txn_date; Type: INDEX; Schema: public; Owner: agent
--

CREATE INDEX idx_txn_date ON public.transactions USING btree (transaction_date);


--
-- Name: idx_txn_distributor; Type: INDEX; Schema: public; Owner: agent
--

CREATE INDEX idx_txn_distributor ON public.transactions USING btree (distributor_id);


--
-- Name: idx_txn_reminder; Type: INDEX; Schema: public; Owner: agent
--

CREATE INDEX idx_txn_reminder ON public.transactions USING btree (reminder_sent_at);


--
-- Name: idx_txn_retailer; Type: INDEX; Schema: public; Owner: agent
--

CREATE INDEX idx_txn_retailer ON public.transactions USING btree (retailer_id);


--
-- Name: payment_replies payment_replies_transaction_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: agent
--

ALTER TABLE ONLY public.payment_replies
    ADD CONSTRAINT payment_replies_transaction_id_fkey FOREIGN KEY (transaction_id) REFERENCES public.transactions(secondary_transaction_id);


--
-- PostgreSQL database dump complete
--

\unrestrict Go7figr0YVQSzTJRp0OVj4d88rJYqJ2fyYU5bGd4kLaPpKWC5w7LEImGBvsrQeY

