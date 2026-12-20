![HoraInfo](custom_components/ha_oraco/brand/logo.png)

# HoraInfo

Monitore portas, tráfego, dispositivos e módulos SFP+ de switches Horaco e OEM compatíveis pelo Home Assistant. A integração é experimental, funciona pela rede local e não altera as configurações do switch.

## Instalação

[![Adicionar ao HACS](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=lucaslucian&repository=ha_oraco&category=integration)

1. Clique no botão acima e confirme a inclusão no HACS. Se preferir, adicione `https://github.com/lucaslucian/ha_oraco` como **repositório personalizado** na categoria **Integração**.
2. No HACS, procure **HoraInfo**, faça o download e reinicie o Home Assistant.
3. Acesse **Configurações → Dispositivos e serviços → Adicionar integração** e procure **HoraInfo**.
4. Informe o IP ou nome do switch, sem `http://`, a porta HTTP (padrão `80`), o usuário e a senha da interface web.
5. Com uma conta de administrador, abra **HoraInfo** na barra lateral.

**Sem HACS** — Copie a pasta [custom_components/ha_oraco](custom_components/ha_oraco) para `<config>/custom_components/ha_oraco`, reinicie o Home Assistant e siga a partir do passo 3.

## Uso

- **Portas e Histórico** — Clique em uma porta para consultar velocidade, tráfego e MACs aprendidos. Em **Histórico**, escolha uma porta ou o switch inteiro e selecione o período.
- **Dispositivos e Mapa de rede** — Filtre por porta, VLAN ou fabricante e clique em **Nomear** para dar um apelido. O mapa mostra onde o switch aprendeu cada MAC. Pode haver outros equipamentos entre a porta e o dispositivo.
- **SFP+** — Consulte temperatura e potência óptica ou clique em **Atualizar DDMI agora** para fazer uma nova leitura, se o módulo e o firmware oferecerem esses dados.
- **Sistema** — Confira as consultas ao switch, as mudanças detectadas e o espaço usado pelo histórico local.

Os sensores também ficam disponíveis para painéis e automações do Home Assistant. Por padrão, as portas são consultadas a cada 30 segundos e a tabela MAC a cada 2 minutos. Nas opções da integração, você pode ajustar a coleta das portas entre 15 e 300 segundos.

## Atualização e diagnóstico

Atualize pelo HACS ou substitua a pasta da instalação manual. Reinicie o Home Assistant e use `Ctrl + F5` se o painel ainda mostrar a versão antiga.

- **Falha na conexão** — Verifique se o Home Assistant alcança a interface HTTP do switch e confira a porta e as credenciais. A compatibilidade depende das páginas CGI do firmware.
- **Fabricante desconhecido** — Abra **Sistema → Base IEEE de fabricantes** e confira o resultado de cada arquivo. A identificação é local. O HoraInfo usa a internet para atualizar os prefixos a cada 30 dias. Em caso de falha, mantém o cache e tenta baixar os arquivos pendentes na inicialização e na verificação diária. MACs privados podem ficar sem identificação mesmo com a base atualizada.

[Relatar problema](https://github.com/lucaslucian/ha_oraco/issues) · [Histórico de alterações](https://github.com/lucaslucian/ha_oraco/commits/main) · [Licença MIT](LICENSE)

Inspirado em [switch-dashboard](https://github.com/byte4geek/switch-dashboard) e [horaco_switch_ha](https://github.com/gtrancillo/horaco_switch_ha).
