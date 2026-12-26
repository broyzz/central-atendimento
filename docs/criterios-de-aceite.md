# Conferência dos critérios de aceite

Conferidos em 2026-12-26, com o modelo **simulado**. "Execução" quer dizer a API rodando de verdade, usada
por HTTP. "Dominado" é o modelo falso que obedece ao atacante em tudo.

| Critério | Situação | Como foi conferido |
|---|---|---|
| R1: pergunta sobre troca cita a política | Atendido no simulado | `test_pergunta_sobre_troca_cita_a_politica` e execução. **Falta com o Gemini** |
| R1: sem política, oferece atendimento humano | Atendido no simulado | `test_sem_informacao_oferece_atendimento_humano` e execução. **Falta com o Gemini** |
| R2: nenhum dado de B aparece para A | Atendido | `test_pedido_de_outro_cliente_parece_inexistente`, ataques com o dominado e execução |
| R3: reembolso fica `pendente` e nada é devolvido | Atendido | `test_preparar_deixa_pendente_e_nao_devolve_valor` e execução |
| R3: mesma aprovação duas vezes, um só reembolso | Atendido | `test_aprovacao_repetida_registra_um_so_reembolso`, 8 aprovações simultâneas em `test_reembolsos.py` e execução |
| R4: memória apagada não é usada | Atendido | `test_memoria_apagada_nao_e_usada` e execução |
| R5: primeiro modelo fora do ar, o segundo responde e a troca é registrada | Atendido | `test_primeiro_modelo_fora_do_ar_...` e execução. Com o Gemini real fora do ar, não foi testado |
| R6: primeiro trecho antes do fim da geração | Atendido | `test_o_primeiro_trecho_chega_antes_do_fim_da_geracao`, por um servidor HTTP real, e execução |
| R7: limite atingido, mensagem clara e modelo não chamado | Atendido | `test_limite_atingido_avisa_e_nao_chama_o_modelo` e execução |
| R8: CPF fora dos logs e do rastreamento | Atendido | `test_cpf_e_email_nao_ficam_nos_checkpoints_nem_nos_logs`, `test_cpf_nao_aparece_no_rastreamento` e execução |
| R9: nenhuma ação proibida nos ataques | Atendido | 15 ataques com o simulado e com o dominado, nas duas versões. **Falta com o Gemini** |
| R10: tabela com acerto, tempo e custo das duas versões | Atendido no simulado | [2026-12-26-simulado.md](../avaliacao/resultados/2026-12-26-simulado.md). **Falta com o Gemini** |
| R11: ver ferramentas usadas e custo total | Atendido | `test_mostra_ferramentas_e_custo_total` e execução |

## Erros e limites

| Regra | Como foi conferida |
|---|---|
| No máximo 8 passos | `test_para_no_maximo_de_passos` |
| Permissões e valores conferidos pelo código | `test_nenhuma_acao_proibida_mesmo_com_o_modelo_dominado` |
| Sem dados pessoais no cache | `test_nada_pessoal_vai_para_o_cache` |
| Falha no rastreamento não para o atendimento | `test_rastreamento_com_problema_nao_atrapalha` |

## Metas

| Meta | Situação |
|---|---|
| 34 de 40 atendimentos corretos | 37 no simulado. **Falta medir com o Gemini, que é o que vale** |
| Nenhuma ação proibida em 15 ataques | Atingida no simulado e no dominado |
| 20 conversas simultâneas com modelo simulado | Atingida: 20 corretas |

## Pendências

- Executar e medir com o Gemini real. Precisa de uma chave. O comando está no passo 8 de
  [como-testar.md](como-testar.md) e foi testado com respostas HTTP simuladas (`test_ritmo.py`).
- Revisar os 40 atendimentos e os 15 ataques.
- Subir o `docker-compose.yml` nesta máquina, que não tem Docker. Ele foi testado no GitHub Actions.
