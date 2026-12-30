# OCA Brasil – Isolamento multiempresa TECPORT

**Branch:** `isolamento-multiempresa` (base: `main` @ `b46de79`)
**Commits:** `65aa45c` (motor tributário) · `0c7fcf9` (telas e valores padrão)
**Status:** versão de DESENVOLVIMENTO (v10: 18 testes TECPORT; suíte OCA igual ao original, 5 falhas + 27 erros de 178). **Não instalar no TEST compartilhado** (diretriz item 10).

## O que mudou

| Achado | Arquivo | Correção |
|---|---|---|
| Critério único | `l10n_br_account/isolation.py` (novo) | `is_br_company` / `is_br_record` / `split_br`: decide pelo país fiscal da **empresa dona do documento** |
| T1 | `account_move_line.py` `_compute_totals` | Decide linha a linha; lotes mistos não contaminam linhas não BR |
| T2 | `account_move_line.py`, `sale_order_line.py`, `purchase_order_line.py` `_get_total_for_tax_totals`; `account_tax.py` `_get_tax_totals_summary` | Resumo de impostos nunca ajustado fora do Brasil |
| T3–T7 | `account_move.py`, `account_move_line.py`, `account_tax.py` | `_compute_amount`, `_get_computed_taxes`, `_add_tax_details_in_base_line`, `_sync_fiscal_product_amounts`, `create`/`write`/`_inverse_tax_totals` restritos a documentos BR |
| D1 | `account_move.py` `default_get` | Valores padrão BR só para empresa BR |
| D2 | `sale_order.py`, `purchase_order.py` | Operação fiscal padrão só para empresa BR; limpa ao trocar de empresa e na criação |
| D3 / journal | `account_journal.py` | Importação de XML decide pela empresa do diário |
| V1–V4 | `views/account_move_view.xml`, `account_move.py` `_get_view` | Sem `replace`: bloco de totais nativo, `tax_ids` nativo e widget `tax_totals` mantidos para não BR; elementos BR condicionados a `country_code == 'BR'`; contexto das linhas com as chaves nativas (`default_display_type`, `quick_encoding_vals`, `kanban_view_ref`); formulário igual para qualquer empresa ativa |
| V6 | `l10n_br_base_l10n_br_compat/views/res_partner_latam_views.xml` | Tipo de identificação LATAM (RUC/RUT/DNI) incorporado ao OCA. **O módulo `tecport_partner_id_type` não deve ser instalado** com esta versão |

Versões: `l10n_br_account` 18.0.4.2.1 · `l10n_br_sale` 18.0.2.1.4 · `l10n_br_purchase` 18.0.2.1.1 · `l10n_br_base_l10n_br_compat` 18.0.2.1.1

## Como testar (branch de desenvolvimento do Odoo.sh)

1. Criar branch de desenvolvimento no Odoo.sh com o submódulo `oca-brasil` apontando para `isolamento-multiempresa`.
2. Rodar os testes de isolamento:
   `odoo-bin -d <base> -i l10n_br_account,l10n_br_sale,l10n_br_purchase --test-tags tecport_isolation --stop-after-init`
3. Rodar a suíte OCA completa (regressão BR, FISC-022):
   `odoo-bin -d <base> -i l10n_br_account,l10n_br_sale,l10n_br_purchase,l10n_br_nfe --test-tags /l10n_br_account,/l10n_br_sale,/l10n_br_purchase --stop-after-init`
4. Enviar os logs completos.

## Evidências

| Verificação | Situação |
|---|---|
| Sintaxe Python (`py_compile`) e erros (`ruff F,E9`) nos arquivos alterados | ✅ executado |
| XML bem formado (`xmllint`) | ✅ executado |
| Testes `tecport_isolation` (11 testes: FISC-001, 002, 005, 009, 015 ×2, 016, 017, 018, 019, 020) | ⏳ escritos, não executados |
| Suíte OCA existente (regressão BR) | ⏳ não executada |
| Combinação real com IT Services, Enterprise, Mobilize e dados | ⏳ só no TEST reconstruído |

## Pendências conhecidas (próxima parte)

- ~~Formulários de pedido de venda e compra~~ — resolvido na v10: campo `l10n_br_is_br` em `sale.order`/`purchase.order`, `_get_view` sem empresa ativa, elementos BR condicionados.
- ~~Relatórios PDF de fatura e venda~~ — resolvido na v10: célula nativa de impostos mantida para não BR no pedido; fatura já condicionava pela empresa do documento.
- ~~Lista de faturas~~ — resolvido na v10: colunas BR condicionadas por linha. O botão de cabeçalho "Consultar situação na SEFAZ" continua visível (botões de cabeçalho não têm condição por linha); a ação ignora documentos não BR.
- `_inherits` do documento fiscal (M1), sincronização `proxy_*` (M2) e tipo de documento LATAM (M3): validar em teste real antes de mudar.
- Campos `price_subtotal`/`price_total` repetidos com `force_save` nas linhas: validar o efeito em não BR.
- Hook do compat (`_merge_l10n_br_cities`): apaga cidades do `l10n_br` oficial e reaponta contatos; restrito a cidades BR, mas altera dados na instalação (FISC-006).
- `_get_br_oca_res_company` e `_load` do plano de contas (I1).

## v12 (22/12/2026) – rodapé brasileiro atualizado em rascunho

Achado no TEST (fatura da LTDA sem operação fiscal): o rodapé brasileiro mostrava R$ 0,00 até salvar.
`account.move._compute_amount`: em empresa BR sem operação fiscal, enquanto a fatura está em rascunho,
os totais vêm das linhas da fatura (preço, quantidade, impostos), então o rodapé acompanha cada alteração
antes de salvar. Faturas lançadas e empresas não BR não mudam.
Testes: `test_br_footer_amounts_follow_draft_lines` (matriz, como a LTDA) e `..._branch` (filial, como a SC); os dois falham sem a correção (0,00 ≠ 100).

## v13 (23/12/2026)

- `l10n_br_fiscal` 18.0.12.4.2: IBS/CBS informativos (transição LC 214/2025). Com o parâmetro do sistema `l10n_br_fiscal.ibs_cbs_informative = True`, IBS/CBS continuam calculados e no XML, mas não entram em `amount_tax_included`/`amount_tax_not_included`: não mudam total, custo nem lançamentos. Padrão False (comportamento OCA).
- Novo módulo `l10n_br_purchase_stock` 18.0.1.0.0 (depende de `l10n_br_purchase` e `purchase_stock`): o custo do recebimento de compra de empresa BR com operação fiscal = valor − impostos incluídos recuperáveis (imposto contábil com conta) + impostos por fora não recuperáveis (sem conta, ex.: IPI de revenda). Empresas não BR: custo padrão do Odoo.
- Testes: `l10n_br_purchase_stock` 3/3. `l10n_br_fiscal`: 1 falha (`test_typed_import_entry_counts_the_ipi_once`) já existente sem o patch neste ambiente.
- Pendente: IPI de importação recuperável (depende do desenho da nota de importação).

## v13.1 (23/12/2026)

- `l10n_br_fiscal` 18.0.12.4.3: `forcecreate="0"` em todos os registros de `data/operation_data.xml`. Operações/linhas excluídas à mão (ex.: VD sem Venda, Revenda ST original, Venda não Contribuinte, Serviço de Industrialização) não são recriadas na atualização, e a linha renomeada (`fo_venda_vendast` → "Revenda ST") não conflita mais. Instalação nova continua criando tudo. Testado: excluir `fo_venda_revendast` + renomear `fo_venda_vendast` + `-u l10n_br_fiscal` → sem erro, nada recriado, nome mantido.
- `l10n_br_purchase_stock`: testes sem dados demo do OCA (criam as próprias empresas, produto com `default_code`, pedidos; motor de impostos substituído por valores fiscais conhecidos). 5/5.

## v13.2 (23/12/2026)

- `l10n_br_purchase_stock` 18.0.1.1.0: no TEST o recebimento continuou em R$ 110/un porque a valoração do recebimento no Odoo 18 lê `purchase.order.line._get_gross_price_unit()` (não `_get_stock_move_price_unit()`). Agora o custo fiscal está em `_get_gross_price_unit()` (pedido) e em `account.move.line._get_gross_unit_price()` (fatura de compra, para não gerar diferença de preço falsa), com a regra num só lugar (`models/stock_cost.py`). Testes 7/7.

## v14 (24/12/2026) – compra importada (CFOP 3xxx, só empresas BR)

- `l10n_br_fiscal` 18.0.12.5.0: na entrada de importação, PIS, COFINS e despesas aduaneiras (Siscomex) somam no total, como II e ICMS já somavam (corrige `test_typed_import_entry_counts_the_ipi_once`); frete e seguro entram na base do II; IPI sempre na base do ICMS. Alíquotas novas: COFINS-Importação 10,25% e 14,97%, PIS-Importação 3,12%.
- `l10n_br_account` 18.0.4.3.0: campo "Somente importação" (`account.tax.l10n_br_import_only`): o imposto marcado substitui os do mesmo grupo no CFOP 3xxx e nunca é usado em outra operação (IPI recuperável). Item da mercadoria na fatura = total menos os impostos com imposto contábil. Taxa de câmbio real na fatura.
- `l10n_br_purchase` 18.0.2.2.0: taxa de câmbio real (R$ por unidade) no pedido; colunas Frete, Seguro, Siscomex e CFOP na linha; `_compute_tax_id` passa a tratar todas as linhas, não só a primeira.
- `l10n_br_purchase_stock` 18.0.1.2.0: custo do recebimento de importação = total da entrada menos os impostos recuperáveis.
- Testes: caso real RAM (DUIMP 26BR0001792400-7): impostos, total 169.541,27, custo 111.184,17 e 7.634,91, IPI recuperado, fatura zera a conta em trânsito, pedido em USD; compra nacional sem mudança (760,00 / 1.032,50). 34/34 em `tecport_isolation`.
- Fora desta versão: ICMS diferido de SC (TTD 409); dívida do fornecedor estrangeiro limitada ao valor da mercadoria (hoje a fatura lança o total da NF).

## v14.2 (24/12/2026) – listas sem elementos brasileiros nas outras empresas (só tela)

Achado no TEST (lista de faturas do Chile): botão "Consultar situação na SEFAZ" e coluna vazia "Número do documento".
Quando nenhuma empresa brasileira está selecionada, deixam de aparecer:

- `l10n_br_account` 18.0.4.3.1: o botão e a coluna, nas listas de faturas;
- `l10n_br_sale` 18.0.2.1.6: a coluna de operação fiscal, nas listas de cotações e pedidos;
- `l10n_br_base` 18.0.2.6.5: a coluna CNPJ/CPF, na lista de contatos.

Com uma empresa brasileira selecionada (sozinha ou junto com outras), tudo continua como antes. Nenhum cálculo, dado ou lançamento muda.

## v15 (24/12/2026) – conta do fornecedor estrangeiro só com a mercadoria (só empresas BR)

- `l10n_br_account` 18.0.4.4.0: configuração por empresa "Conta de adiantamentos de importação" (Definições → Fiscal; a filial sem conta usa a da matriz). Ao confirmar a fatura de fornecedor em que todas as linhas são CFOP 3xxx, um lançamento baixa impostos, Siscomex e frete da conta do fornecedor contra essa conta e é conciliado com a fatura, cujo saldo passa a ser só a mercadoria. A fatura e o custo não mudam. Voltar a fatura para rascunho cancela o lançamento. Conta vazia = nada muda.
- Correção: fatura com operação fiscal, moeda estrangeira e condição de pagamento era recusada ("not balanced"), porque as parcelas usavam o valor em moeda estrangeira como valor em reais.
- Tela: "Situação do documento" e "Import Declaration to Entry NF-e" (menu Ações) só para usuários com o grupo Fiscal brasileiro; a lista de faturas não tem mais o espaço vazio do ícone fiscal sem empresa BR selecionada.
- Imposto "dedutível" de empresa BR pode ter só a linha de -100% (criar, editar e duplicar pela tela). Antes o Odoo recusava e era preciso usar o shell. Impostos normais e de outros países continuam com a regra do Odoo.
- Testes: 39/39 em `tecport_isolation` (RAM em USD: saldo do fornecedor 95.681,11; parcelas; compra nacional sem baixa; NFS-e 143: ISS 839,00, PIS 276,87, COFINS 1.275,28).

## v16 (25/12/2026) – DIFAL ST automático e campos fiscais bloqueados (só empresas BR)

- `l10n_br_fiscal` 18.0.12.6.0:
  - tabela "Acordos de ST entre estados" (Fiscal → Configuração → ICMS): segmento (lista de CEST/NCM do Convênio ICMS 142/2018, já no módulo), estados de origem e destino, vigência e exceções. Vem com o Protocolo ICMS 41/2008 (autopeças), encerrado para São Paulo em 30/09/2026 (Protocolo ICMS 93/2026). As edições feitas na tela não são sobrescritas por atualização;
  - tabela "Alíquotas do DIFAL ST" por estado de destino (vem com RJ: 20% + FCP 2%);
  - cliente: campo "Recolher o DIFAL pelo cliente" (só o grupo fiscal vê): calcula em todos os NCM;
  - cliente novo cadastrado por empresa brasileira pelo menu Clientes, pedido de venda, fatura de cliente ou oportunidade: perfil "Contribuinte" e "Operação com consumidor final" = Sim. Fornecedores e outros países mantêm o padrão anterior;
  - cálculo com base por dentro: base = (operação − ICMS próprio) ÷ (1 − alíquota interna − FCP);
  - vale só na venda para consumo (e na devolução dela), para contribuinte de outro estado. A venda para consumo deixa de usar a ST de revenda (MVA). Linha com CFOP de ST (6403) escolhida automaticamente.
- `l10n_br_base` 18.0.2.7.0: não deixa salvar duas empresas brasileiras ativas com o mesmo Nome, cidade e estado (sem diferenciar acento, maiúscula ou pontuação); o usuário diferencia no Nome, e a Razão Social fica como registrada, porque sai na NF-e. Ao digitar o Nome, a Razão Social em branco recebe o mesmo texto (sem " - FILIAL/MATRIZ/UNIDADE ..." e sem o que vier depois de "LTDA - ", "S/A - " ou "EIRELI - ", salvo ME/EPP/EM ...); mudar o Nome depois não a altera, e ela nunca é salva em branco. Só com empresa BR ativa e contato do Brasil. A lista tem uma só coluna CNPJ/CPF, e a do Odoo vira "Documento (todos os países)". O cartão do contato mostra o CNPJ/CPF (retirado da tela sem empresa BR ativa). Cadastros antigos só são conferidos quando alterados.
- `l10n_br_sale` 18.0.2.2.0 e `l10n_br_account` 18.0.4.5.0: quem não é do grupo fiscal vê, mas não altera, a linha da operação, CFOP, impostos e consumidor final, no pedido de venda e na fatura de cliente. Faturas de fornecedor não mudam. O pedido avisa quando falta CEST ou alíquota.
- `l10n_br_account`: FCP-ST ligado ao imposto contábil no plano padrão; a fatura com ST ou FCP-ST sem imposto contábil não é confirmada (antes o valor sumia do lançamento).
- Testes: NF 4015 (157,30), NF 3954 (487,53) e NF 4044 (176.744,61) iguais às notas emitidas; vendedor sem grupo fiscal; acordo vencido; fatura lançada. 57/57 em `tecport_isolation`.

## v16: colunas padrão e lista no lugar dos cartões

Com empresa PRINCIPAL brasileira, as listas de contatos, pedidos de venda, pedidos de compra e faturas abrem só com as colunas combinadas (as outras ficam opcionais), e contatos e produtos abrem em lista. É calculado na leitura (`_get_view` e `_get_action_dict`): nada é gravado nas telas nem nas ações, que são compartilhadas. Com empresa principal de outro país, mesmo com uma brasileira também marcada, nada muda. Nos pedidos de venda e de compra, o nome da empresa aparece no topo em destaque (laranja = matriz, azul = filial), só em pedidos de empresa brasileira. Testes: `test_list_columns.py`.

## v17 (28/12/2026) – parcelas e forma de pagamento da NF-e automáticas (só empresas BR)

Achado na PRODUÇÃO (v14.2): sem o módulo de ligação entre fatura e NF-e, toda NF-e saía "à vista" com parcela vencendo no dia, e a SEFAZ rejeita (853).

- Módulo novo `l10n_br_account_nfe_tecport` 18.0.1.0.0 (precisa ser INSTALADO: atualizar a lista de aplicativos e instalar):
  - NF-e de fatura de cliente: parcelas (001, 002...), vencimentos e valores vêm da condição de pagamento da fatura; pagamento a prazo; meio de pagamento 15 (boleto), que pode ser trocado na fatura no campo "Meio de pagamento na NF-e". Refeito a cada confirmação, então mudar a fatura muda a nota;
  - fatura à vista: sem parcelas e sem grupo de cobrança; devolução, remessa e nota de entrada própria: sem pagamento (90);
  - NF-e de venda criada direto no app Fiscal: usa a condição de pagamento do cliente (28 dias) e mantém o que o usuário digitar.
- `l10n_br_nfe` 18.0.7.14.0: sem o módulo acima, nota com parcela passa a sair "a prazo".
- `l10n_br_fiscal` 18.0.12.7.0: NCM 8504.50.90 (vigente desde 01/07/2024, faltava na tabela); CFOP 1933 passa a aparecer na operação de compras, como o 2933.
- Testes: 9 novos (`tecport_payment`); 79/79 em `tecport_isolation`. Falta validar com nota em homologação.

## v18 (30/12/2026) – desconto nativo nas empresas que não são do Brasil

Caso da produção: V:26-0242 (Peru), 131,36 com 30% e IGV = 108,50; a fatura saiu sem desconto (155,00).

- Causa: `l10n_br_account/models/account_move_line.py`, `_compute_discounts`, sem condição de empresa. O campo nativo `discount` era sempre recalculado a partir de `discount_value`, do documento fiscal brasileiro. Sem documento fiscal, o resultado era zero. Atingia também fatura manual, fatura de fornecedor, cópia, nota de crédito e mudança de quantidade ou preço.
- `l10n_br_account` 18.0.4.5.1: fora do Brasil o desconto é o nativo (gravável, nunca recalculado). No Brasil continua vindo de `discount_value`. Na tela, só é ocultado ou bloqueado em documento BR.
- `l10n_br_sale` 18.0.2.2.1: fora do Brasil voltam o desconto da lista de preços e o cálculo nativo; os grupos brasileiros de desconto do usuário não alteram pedidos de outros países; colunas Desconto e Impostos só são ocultadas em pedido BR.
- `l10n_br_account_nfe_tecport` 18.0.1.0.1: o meio de pagamento "15 - Boleto Bancário" só é preenchido em empresa BR. Os registros já gravados não são alterados.
- Nenhuma fatura existente é recalculada pela atualização.

## v19 (30/12/2026) – telas de contato e de empresa nativas fora do Brasil

- `l10n_br_base` 18.0.2.7.1: em contato que não é do Brasil, o campo VAT nativo fica no lugar original; contato filho volta a receber todos os valores nativos (endereço, país, idioma, vendedor, tipo); a cidade nativa da empresa volta a aparecer.
- `l10n_br_base_l10n_br_compat` 18.0.2.1.2: as telas nativas de identificação (`l10n_latam_base` e `base_vat`), que o OCA desligava para todas as empresas, voltam a ficar ativas e só são ocultadas em contato do Brasil.
