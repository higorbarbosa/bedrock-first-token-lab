# Hands-on | Measuring buffered and streaming response times with Amazon Bedrock and Amazon API Gateway

[Português do Brasil · guia rápido](README.pt-BR.md)

## Meet the First Token Lab API

Imagine a support agent waiting for a suggested reply while a customer waits in chat. Does the agent have to wait for the model to finish the last sentence before reading the first?

The First Token Lab API has two routes. One delivers the full answer at once. The other sends pieces as they become available. Both send the same question to Amazon Nova Micro.

From CloudShell, you’ll measure when the first byte of the response body arrives and when the last one does. Compare both times before choosing a route for the chat.

**Time** 20–30 minutes including cleanup · **Region** us-east-1 · **Estimated cost** under US$0.01 for four small requests

[CloudFormation template](lab.yaml) · [Python client](measure.py) · [Sample results](#5-compare-client-latency-with-cloudwatch-logs) · [Cleanup](#7-clean-up-the-lab)

## Architecture

![CloudShell calls two API Gateway routes backed by one Lambda function. Amazon Bedrock generates the response, and CloudWatch Logs records the function timings.](images/architecture.png)

[Open the editable SVG](images/architecture.svg)

**Follow the numbers in the diagram.** Both requests follow **1 → 2 → 3 → 4**. Read the upper arrows for `/buffered` and the lower arrows for `/stream`. Step **5** shows where to check what Lambda measured during each request.

1. **Sign the request in AWS CloudShell.** The Python client signs a GET request with temporary AWS credentials and passes it to curl. API Gateway checks the signature and the caller’s permission to invoke the route.
2. **Select the delivery mode in API Gateway.** Both routes invoke the same Node.js function. The integration for `/buffered` waits for the complete response. The integration for `/stream` lets API Gateway forward text as it arrives.
3. **Send the prompt to Amazon Bedrock.** Lambda asks Nova Micro to write the same support guide with the same inference settings. On the upper path, `Converse` returns the finished answer. On the lower path, `ConverseStream` delivers text fragments as the model generates them.
4. **Follow the response back to CloudShell.** Lambda sends the answer through API Gateway to curl. Python records when it reads the first byte of the response body and when it finishes reading. The interval between those two measurements tells you how much time the reader has to start reading before the answer finishes.
5. **Check the Lambda timings in CloudWatch Logs.** Lambda logs the mode, first text time, total handler time, output token count and stop reason. On the buffered path, `firstMs` measures when Lambda has the complete answer. On the streamed path, it measures when Lambda sees the first text fragment. Step 5 of the lab compares those values with the client measurements.

| Route | Bedrock operation | What the client receives |
| --- | --- | --- |
| `GET /buffered` | `Converse` | The complete answer in one response after generation finishes. |
| `GET /stream` | `ConverseStream` | Plain text as Lambda forwards each text fragment through API Gateway. |

CloudShell measures response delivery. CloudWatch Logs records when Lambda receives text and finishes processing. Compare both timelines to see where the client waits.

## Hands-on lab

### 1. Check model access and permissions

#### Explore the project

📂 **bedrock-first-token-lab/**<br>
├─ 📄 [`lab.yaml`](lab.yaml) — defines both routes<br>
└─ 📄 [`measure.py`](measure.py) — times signed requests

☁️ **What will we create on AWS?**

Deployment starts with `aws cloudformation create-stack`. API Gateway exposes buffered and streaming routes to one Lambda function. An IAM role grants model access and CloudWatch Logs records timings.

In the AWS console, select **US East (N. Virginia)**. Open **Amazon Bedrock → Models**, search for **Nova Micro**, select the model, and check **In-Region**. Look for the model ID **amazon.nova-micro-v1:0**. Confirm your account can invoke this model in the Region before deploying.

![Bedrock Models with Nova Micro selected and In-Region routing in the details panel.](images/bedrock-catalog.png)

**Permissions.** Use a sandbox role authorized to use CloudShell, manage this CloudFormation stack and its REST API, Lambda function, log group, and IAM role, and pass the execution role to Lambda. The caller also needs execute-api\:Invoke for both GET methods and logs\:FilterLogEvents for the lab log group. The template creates a separate Lambda role limited to two inference actions on Nova Micro and writes to the lab log group. Review the template before acknowledging CAPABILITY\_IAM.

**Estimated cost.** Budget less than US$0.01 for one four-call run in us-east-1 at the rates used here, before credits or free tiers. This assumes a fresh stack, small responses, no paid add-ons, and immediate cleanup. It is an estimate, not a billing record.

| Component                                                     | Assumption for one run                                                  | Estimated USD |
| ------------------------------------------------------------- | ----------------------------------------------------------------------- | ------------- |
| [Bedrock](https://aws.amazon.com/bedrock/pricing/)            | Up to 400 input and 1,024 output tokens at $0.035 and $0.14 per million | \< $0.0002    |
| [Lambda](https://aws.amazon.com/lambda/pricing/)              | Four 512 MB invocations, up to 25 seconds each                          | \< $0.001     |
| [API Gateway](https://aws.amazon.com/api-gateway/pricing/)    | Four small REST requests and a few KB of traffic                        | \< $0.0001    |
| [CloudWatch Logs](https://aws.amazon.com/cloudwatch/pricing/) | Under 1 MB of standard logs, removed with the stack                     | \< $0.001     |

### 2. Deploy the Two Endpoints with AWS CloudFormation

Download [lab.yaml](lab.yaml) using the **Download raw file** button. Notice the difference between the two integration URIs. The streaming method uses the response-streaming-invocations path and sets ResponseTransferMode to STREAM. Both integrations invoke Lambda through POST even though the client calls GET.

Open **CloudShell** in us-east-1. Choose **Actions → Upload file**, select **lab.yaml**, and wait for the upload confirmation. Use an unused stack name and keep the same terminal open until cleanup. The command below generates a unique suffix. If creation fails, inspect the stack events before continuing.

```bash
export AWS_DEFAULT_REGION=us-east-1 AWS_PAGER=""
export STACK="aip-stream-$(date +%s)"
aws cloudformation validate-template --template-body file://lab.yaml --query Capabilities
aws cloudformation create-stack --stack-name "$STACK" --template-body file://lab.yaml --capabilities CAPABILITY_IAM
aws cloudformation wait stack-create-complete --stack-name "$STACK"
```

Go to **CloudFormation → Stacks**, filter by the stack name, and check for **CREATE\_COMPLETE**. Your suffix will differ from the one in this example.

![CloudFormation Stacks filtered to the completed lab deployment in us-east-1.](images/stack-status.png)

### 3. Verify the Integration Before Testing

Open **API Gateway → APIs**, choose the REST API named after your stack, and open **Resources**. Expand both paths. Each should have one GET method.

Choose **/stream → GET → Integration request**. Verify that Lambda proxy integration is **True** and Response transfer mode is **Stream**. Compare these settings with **/buffered → GET**, which uses **Buffered**. On both methods, check **Method request → Authorization** for AWS\_IAM.

![API Gateway shows both GET routes and the Stream response transfer mode for the Lambda proxy.](images/api-integration.png)

### 4. Measure the First Body Byte with curl

Download [measure.py](measure.py) and upload it through **CloudShell → Actions → Upload file**. It reads the stack output, verifies the destination against the API resource, and uses the current session to sign each request. The signed headers go to curl through standard input. No access keys need to be copied into a script.

In the same CloudShell session, run the script once.

```bash
python3 measure.py
```

The test calls the buffered endpoint, then the streaming endpoint twice, then the buffered endpoint again. This gives you a second observation for each mode without treating the first invocation as representative.

### 5. Compare Client Latency with CloudWatch Logs

The first timer stops when Python reads the first byte of the response body from curl. The second stops at the end of the body. Both include the HTTP exchange and client overhead after the timer starts. These are client observations, not the native Bedrock TimeToFirstToken metric.

| Run | Mode     | First body byte | Complete body | Time available to start reading |
| --- | -------- | --------------- | ------------- | ------------------------------- |
| 1   | Buffered | 1,435 ms        | 1,436 ms      | 1 ms                            |
| 2   | Stream   | 303 ms          | 734 ms        | 431 ms                          |
| 3   | Stream   | 353 ms          | 784 ms        | 431 ms                          |
| 4   | Buffered | 764 ms          | 766 ms        | 2 ms                            |

**Look at runs 3 and 4.** The streamed answer finished 18 ms later, yet the first byte arrived 411 ms earlier. An agent could begin reading while the model continued generating text. A dashboard that only tracks completion time would miss that difference.

To see what happened inside Lambda, wait for log delivery and run the following CloudWatch Logs query from CloudShell. It prints the mode, first text time, total handler time, output token count, and stop reason, in that order.

```bash
{ echo 'Mode First_ms Total_ms Tokens Stop_reason'; aws logs filter-log-events --log-group-name "/aws/lambda/$STACK" \
  --filter-pattern '"firstMs"' --query 'events[].message' --output text \
  | grep -o '{.*}' | jq -r '[.mode,.firstMs,.totalMs,.tokens,.reason] | @tsv'; } | column -t
```

![CloudShell shows client timings above the CloudWatch Logs query and Lambda timing results.](images/cloudshell-results.png)

In run 3, the Lambda handler saw the first text delta at **208 ms**. The client saw the first body byte at **353 ms**. The timers start at different points. The gap includes work outside the handler, so you cannot attribute the entire difference to API Gateway. On the buffered path, firstMs records when the full Converse result was available to Lambda.

All four invocations ended with **end\_turn**. The output lengths varied from 115 to 129 tokens. Treat this as a functional test of incremental delivery. For a performance study, collect more samples, separate cold starts, alternate the order, and compare similarly sized outputs.

### 6. Troubleshoot the Results

| Symptom                              | What to check                                                                                                                  |
| ------------------------------------ | ------------------------------------------------------------------------------------------------------------------------------ |
| HTTP 403 from API Gateway            | Verify the active identity has execute-api\:Invoke on the lab stage. An unsigned browser request will fail.                    |
| HTTP 502 or a failed invocation      | Open the Lambda log group and check the model ID, regional access, invocation permissions, and integration URI.                |
| First and last bytes arrive together | Verify STREAM on the deployed method, the streaming invocation URI, incremental writes in Lambda, and curl’s no-buffer option. |
| No timing rows in CloudWatch Logs    | Wait for ingestion, check the Region and stack name, then inspect the function logs for an exception before the timing record. |

### 7. Clean Up the Lab

Check that the printed stack name matches the stack you created. Delete only that stack. CloudFormation removes the API, Lambda function, invocation permissions, execution role, and log group. Save your measurements first.

```bash
echo "$STACK"
```

```bash
aws cloudformation delete-stack --stack-name "$STACK"
aws cloudformation wait stack-delete-complete --stack-name "$STACK" && echo STACK_REMOVED
```

Confirm **STACK\_REMOVED** and verify that the stack is absent from the active stacks list. Remove the two uploaded lab files from CloudShell if you no longer need them. If deletion fails, check CloudFormation Events for the resource that remains.
