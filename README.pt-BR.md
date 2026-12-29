# Hands-on | Medindo a latência de respostas com e sem streaming

[English · guia completo com capturas](README.md)

Em um chat, o primeiro trecho pode aparecer bem antes da última palavra. Vamos comparar o primeiro byte e a duração total com o mesmo prompt nas duas rotas.

## Conhecendo a estrutura do projeto

📂 **bedrock-first-token-lab/**<br>
├─ 📄 [lab.yaml](lab.yaml) — define as duas rotas<br>
└─ 📄 [measure.py](measure.py) — mede chamadas assinadas

☁️ Criação na AWS · aws cloudformation create-stack — O API Gateway expõe rotas com buffer e streaming para a mesma Lambda. Uma função IAM permite acessar o modelo e o CloudWatch Logs registra os tempos.

## 1. Prepare o CloudShell

Use uma conta de testes em us-east-1 com acesso ao Nova Micro e permissões para criar a stack, passar funções IAM e invocar a API. A execução pode gerar custos. Baixe os dois arquivos acima com **Download raw file**. No CloudShell, escolha **Actions → Upload file** para cada um. Confira os nomes e valide o template.

```bash
ls -l lab.yaml measure.py
export AWS_DEFAULT_REGION=us-east-1 AWS_PAGER=""
export STACK="aip-stream-$(date +%s)"
aws cloudformation validate-template --template-body file://lab.yaml --query Capabilities
```

## 2. Crie os recursos

Revise as permissões em lab.yaml antes de aceitar CAPABILITY_IAM. Mantenha o mesmo terminal para preservar STACK.

```bash
aws cloudformation create-stack --stack-name "$STACK" --template-body file://lab.yaml --capabilities CAPABILITY_IAM
aws cloudformation wait stack-create-complete --stack-name "$STACK"
```

## 3. Compare os resultados

Compare o tempo até o primeiro byte com o tempo total. Confira os logs da Lambda para separar o início da geração da entrega ao cliente.

```bash
python3 measure.py
```

## 4. Limpeza

Exclua apenas a stack criada neste terminal. Confirme a remoção no CloudFormation.

```bash
aws cloudformation delete-stack --stack-name "$STACK"
aws cloudformation wait stack-delete-complete --stack-name "$STACK" && echo STACK_REMOVED
```
