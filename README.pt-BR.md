# Hands-on | Medindo a latência de respostas com e sem streaming

[English · guia completo com capturas](README.md)

## Conhecendo a API do First Token Lab

Imagine um atendente esperando uma sugestão de resposta enquanto o cliente aguarda no chat. Para começar a ler, ele precisa esperar até que o modelo termine a última frase?

O First Token Lab é uma API de teste com duas rotas. Uma entrega o texto inteiro de uma vez. A outra envia trechos à medida que ficam disponíveis. As duas levam a mesma pergunta ao Amazon Nova Micro.

No CloudShell, você vai medir quando chega o primeiro byte do corpo da resposta e quando chega o último. Compare os dois tempos antes de decidir qual rota usaria no chat.

## Arquitetura da solução

![Fluxo das chamadas na AWS](images/architecture.png)

As duas rotas do API Gateway chamam a mesma função Lambda. O que muda é a forma de entregar o texto gerado pelo Amazon Bedrock.

## Conhecendo a estrutura do projeto

📂 **bedrock-first-token-lab/**<br>
├─ 📄 [lab.yaml](lab.yaml) — define as duas rotas<br>
└─ 📄 [measure.py](measure.py) — mede chamadas assinadas

☁️ **O que vamos criar na AWS?**

A implantação começa com `aws cloudformation create-stack`. O API Gateway expõe rotas com buffer e streaming para a mesma Lambda. Uma função IAM permite acessar o modelo e o CloudWatch Logs registra os tempos.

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
