# Designing Foundation Model APIs for Generative AI Workloads on AWS

**Higor Barbosa** · AWS Certified Generative AI Developer – Professional · AIP-C01 · Skill 2.5.1

How soon can a support agent start reading an answer? In one pair of calls, the streamed response delivered its first body byte in **353 ms** versus **764 ms** for the buffered response, even though the full streamed response finished 18 ms later.

[Start the hands-on lab](#hands-on-measuring-buffered-and-streaming-responses-with-amazon-bedrock) · [CloudFormation template](lab.yaml) · [Measurement script](measure.py) · [Practice questions](#practice-exam-questions-for-aip-c01) · [Console screenshots](images/README.md) · [Architecture overview](images/cover.png)

> **AWS Certified Generative AI Developer - Professional - Exam Guide (AIP-C01)**  
> **Content Domain 2:** Implementation and Integration  
> **Task 2.5:** Implement application integration patterns and development tools.  
> **Skill 2.5.1:** Create FM API interfaces to address the specific requirements of GenAI workloads.

## Article Overview

**What you will learn:** How to design an Amazon API Gateway interface for Amazon Bedrock, deliver incremental responses with ConverseStream, enforce per-tenant token budgets with Amazon DynamoDB, and recover from throttling without duplicating output. We will also compare buffered responses, Server-Sent Events (SSE), WebSockets, and asynchronous jobs, then apply these patterns to five AIP-C01 practice questions.


***

## Introduction: Why Does the User Wait 18 Seconds for the First Word?

![API Gateway and Lambda forward requests to Bedrock, which streams the response back.](images/architecture.png)

Imagine a customer support platform that uses Amazon Bedrock to help agents answer questions. An engineer tests a new model and sees the first text delta after 800 milliseconds. In the production console, the agent stares at an empty chat window for 18 seconds. Then the entire answer appears at once.

The team increases the memory allocated to AWS Lambda. Nothing changes. They switch to a smaller Foundation Model (FM). The answer arrives sooner, but the agent still waits for the last word before seeing the first.

Where would you look next?

![Three LLM API challenges: long responses, variable latency, and managing conversation context.](images/challenges.png)

Three characteristics of Generative AI workloads change the way we design an API.

* **Variable response size.** The same endpoint can return a one-line answer or a detailed troubleshooting guide.
* **Variable latency.** An application can receive the first token quickly and spend several more seconds generating the rest.
* **Conversation state.** A short follow-up such as “Does that apply to my plan?” may require a long conversation history, retrieved documents, and account information.

For the AIP-C01 exam, start by identifying what the caller needs to receive and when. A support agent wants to start reading immediately. A reporting system may need a complete, validated JSON document. Both can use the same model and require different API designs.

## Hands-On: Measuring Buffered and Streaming Responses with Amazon Bedrock

What if the agent could start reading **431 milliseconds before the last byte arrived**, even when the complete answer took slightly longer? That happened in our test. Let’s reproduce the experiment and see where the time went.

**Level:** Intermediate · **Time:** 20–30 minutes including cleanup · **Region:** US East (N. Virginia), us-east-1

### 1. Define the Experiment and Check Model Access

To investigate the delay in the support console, use AWS CloudShell as the client. Two IAM-authorized GET methods on one Regional REST API invoke the same Node.js Lambda function. Both paths send a fixed, synthetic support prompt to Amazon Nova Micro with the same inference settings.

* **GET /buffered** calls Converse and returns the complete answer in a Lambda proxy response.
* **GET /stream** calls ConverseStream and writes each text delta to a plain-text HTTP response. We use raw text so the first body byte belongs to the answer, without an SSE event header.

This isolates the two delivery paths. The lab omits the production token ledger, cache, and retry loop. A fixed prompt keeps request size predictable and avoids sending customer data.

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

<details>
<summary>View lab.yaml</summary>

```yaml
AWSTemplateFormatVersion: '2010-09-09'
Description: Compare buffered and streamed Amazon Bedrock text in us-east-1
Resources:
  Logs:
    Type: AWS::Logs::LogGroup
    Properties:
      LogGroupName: !Sub '/aws/lambda/${AWS::StackName}'
      RetentionInDays: 1
  Role:
    Type: AWS::IAM::Role
    Properties:
      AssumeRolePolicyDocument:
        Version: '2012-10-17'
        Statement:
          - Effect: Allow
            Principal: {Service: lambda.amazonaws.com}
            Action: sts:AssumeRole
      Policies:
        - PolicyName: LabOnly
          PolicyDocument:
            Version: '2012-10-17'
            Statement:
              - Effect: Allow
                Action: ['bedrock:InvokeModel', 'bedrock:InvokeModelWithResponseStream']
                Resource: arn:aws:bedrock:us-east-1::foundation-model/amazon.nova-micro-v1:0
              - Effect: Allow
                Action: ['logs:CreateLogStream', 'logs:PutLogEvents']
                Resource: !GetAtt Logs.Arn
  Handler:
    Type: AWS::Lambda::Function
    Properties:
      FunctionName: !Ref AWS::StackName
      Role: !GetAtt Role.Arn
      Runtime: nodejs22.x
      Handler: index.handler
      MemorySize: 512
      Timeout: 25
      Code:
        ZipFile: |
          const {BedrockRuntimeClient, ConverseCommand, ConverseStreamCommand} =
            require('@aws-sdk/client-bedrock-runtime');
          const client = new BedrockRuntimeClient({maxAttempts: 1});
          const input = {
            modelId: 'amazon.nova-micro-v1:0',
            messages: [{role: 'user', content: [{text:
              'Write a 120-word guide for a support agent troubleshooting slow chat responses.'}]}],
            inferenceConfig: {temperature: 0, maxTokens: 256}
          };
          exports.handler = awslambda.streamifyResponse(async (event, raw) => {
            const start = Date.now();
            const mode = event.path.split('/').pop();
            let firstMs, tokens, reason;
            if (mode === 'buffered') {
              const result = await client.send(new ConverseCommand(input));
              const text = result.output.message.content.map(c => c.text || '').join('');
              firstMs = Date.now() - start;
              tokens = result.usage.outputTokens;
              reason = result.stopReason;
              raw.write(JSON.stringify({statusCode: 200,
                headers: {'Content-Type': 'text/plain'}, body: text}));
              raw.end();
            } else {
              const result = await client.send(new ConverseStreamCommand(input));
              const out = awslambda.HttpResponseStream.from(raw, {
                statusCode: 200, headers: {'Content-Type': 'text/plain'}
              });
              for await (const part of result.stream) {
                const text = part.contentBlockDelta?.delta?.text;
                if (text) {
                  firstMs ??= Date.now() - start;
                  out.write(text);
                }
                if (part.messageStop) reason = part.messageStop.stopReason;
                if (part.metadata) tokens = part.metadata.usage.outputTokens;
              }
              if (!reason) throw Error('Incomplete stream');
              out.end();
            }
            console.log(JSON.stringify({mode,firstMs,totalMs:Date.now()-start,tokens,reason}));
          });
  Api:
    Type: AWS::ApiGateway::RestApi
    Properties:
      Name: !Ref AWS::StackName
      EndpointConfiguration: {Types: [REGIONAL]}
  Pathbuffered:
    Type: AWS::ApiGateway::Resource
    Properties:
      RestApiId: !Ref Api
      ParentId: !GetAtt Api.RootResourceId
      PathPart: buffered
  Getbuffered:
    Type: AWS::ApiGateway::Method
    Properties:
      RestApiId: !Ref Api
      ResourceId: !Ref Pathbuffered
      HttpMethod: GET
      AuthorizationType: AWS_IAM
      Integration:
        Type: AWS_PROXY
        IntegrationHttpMethod: POST
        ResponseTransferMode: BUFFERED
        Uri: !Sub 'arn:aws:apigateway:us-east-1:lambda:path/2015-03-31/functions/${Handler.Arn}/invocations'
  Permitbuffered:
    Type: AWS::Lambda::Permission
    Properties:
      Action: lambda:InvokeFunction
      Principal: apigateway.amazonaws.com
      FunctionName: !Ref Handler
      SourceArn: !Sub 'arn:aws:execute-api:us-east-1:${AWS::AccountId}:${Api}/lab/GET/buffered'
  Pathstream:
    Type: AWS::ApiGateway::Resource
    Properties:
      RestApiId: !Ref Api
      ParentId: !GetAtt Api.RootResourceId
      PathPart: stream
  Getstream:
    Type: AWS::ApiGateway::Method
    Properties:
      RestApiId: !Ref Api
      ResourceId: !Ref Pathstream
      HttpMethod: GET
      AuthorizationType: AWS_IAM
      Integration:
        Type: AWS_PROXY
        IntegrationHttpMethod: POST
        ResponseTransferMode: STREAM
        Uri: !Sub 'arn:aws:apigateway:us-east-1:lambda:path/2021-11-15/functions/${Handler.Arn}/response-streaming-invocations'
  Permitstream:
    Type: AWS::Lambda::Permission
    Properties:
      Action: lambda:InvokeFunction
      Principal: apigateway.amazonaws.com
      FunctionName: !Ref Handler
      SourceArn: !Sub 'arn:aws:execute-api:us-east-1:${AWS::AccountId}:${Api}/lab/GET/stream'
  Deployment:
    Type: AWS::ApiGateway::Deployment
    DependsOn: [Getbuffered, Getstream]
    Properties:
      RestApiId: !Ref Api
      StageName: lab
Outputs:
  BaseUrl:
    Value: !Sub 'https://${Api}.execute-api.us-east-1.amazonaws.com/lab'
```

</details>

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

<details>
<summary>View measure.py</summary>

```python
import os, subprocess, time, boto3
from botocore.awsrequest import AWSRequest
from botocore.auth import SigV4Auth
# Resolve the stack output and verify the API hostname.
region = 'us-east-1'
session = boto3.Session(region_name=region)
stack = session.client('cloudformation').describe_stacks(
    StackName=os.environ['STACK'])['Stacks'][0]
base = next(x['OutputValue'] for x in stack['Outputs'] if x['OutputKey']=='BaseUrl')
api = next(x['PhysicalResourceId'] for x in session.client('cloudformation')
           .list_stack_resources(StackName=os.environ['STACK'])['StackResourceSummaries']
           if x['LogicalResourceId']=='Api')
assert base == 'https://'+api+'.execute-api.us-east-1.amazonaws.com/lab'
# Measure body delivery with an IAM-signed GET request.
def measure(mode):
    url = base + '/' + mode
    req = AWSRequest(method='GET', url=url)
    SigV4Auth(session.get_credentials().get_frozen_credentials(),
              'execute-api', region).add_auth(req)
    headers = ''.join(f'header = "{k}: {v}"\n' for k,v in req.headers.items())
    with subprocess.Popen(['curl','-q','-fsSN','--max-time','35','-K','-',url],
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE) as p:
        start = time.perf_counter()
        p.stdin.write(headers.encode())
        p.stdin.close()
        first = p.stdout.read(1)
        first_ms = (time.perf_counter()-start)*1000
        body = first + p.stdout.read()
        total_ms = (time.perf_counter()-start)*1000
        if p.wait() or not body:
            raise RuntimeError('Check the HTTP status and Lambda logs')
        print(f'{mode:12} {first_ms:10.0f} {total_ms:10.0f} {len(body):8}',flush=True)
# Reverse the order for the second pair.
print('Mode           First ms   Total ms    Bytes')
for mode in ['buffered','stream','stream','buffered']:
    measure(mode)
```

</details>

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

**AIP-C01 Exam Takeaway:** When a scenario asks for faster feedback, measure the first usable output at the client. When it asks for faster completion, measure the full response. Those requirements can point to different solutions.

The lab used a fixed prompt. Once agents can submit their own messages, the first decision is which requests should reach the model.

## Request Validation at the Edge: Protecting Lambda and Amazon Bedrock

Consider a client that sends an empty message, requests 100,000 output tokens, or supplies a model identifier that the tenant cannot use. Which checks belong in Amazon API Gateway?

![API Gateway rejects an invalid payload with HTTP 400 before invoking Lambda or Amazon Bedrock.](images/validation.png)

### 1. Reject Malformed Requests with a Request Validator

For an API Gateway REST API, associate a request model with the expected content type and enable body validation on the method. A JSON schema can require a nonempty message and restrict an application-defined output limit to an integer within an allowed range. A request that fails validation receives **HTTP 400** before the integration runs.

Make sure the model matches the content type. Test an unsupported content type explicitly. A schema that never matches the incoming payload will leave a gap in validation.

### 2. Separate Transformation from Authorization

A legacy CRM sends a field named customerQuestion. In a non-proxy integration, a **Velocity Template Language (VTL)** mapping template can rename the field to message. In a Lambda proxy integration, the function can normalize the incoming event and construct the Bedrock request.

Derive the tenant from an authenticated identity and check the caller’s permissions before retrieving conversation history. A valid JSON document can still request another customer’s data. An API key identifies a usage plan consumer and should never serve as the sole proof of identity.

## End-to-End Response Streaming with Amazon Bedrock

Return to the 18-second delay. The Lambda function already uses **ConverseStream**, but it appends each text delta to a string and returns the string after the loop ends. The application has effectively converted a streaming invocation into a buffered response.

![Buffered responses delay the first visible token. Streaming displays text as Bedrock generates it.](images/streaming.png)

### 1. Choose the Bedrock Runtime Operation

Use **ConverseStream** for a common conversation interface across supported models. Use **InvokeModelWithResponseStream** when you need a model-native request and response format. Verify streaming support for the selected model and grant the execution role the required bedrock\:InvokeModelWithResponseStream permission.

A ConverseStream response contains several event types. Forward text from contentBlockDelta events, inspect the stop reason in messageStop, and capture usage from the metadata event. A successful connection alone does not prove that generation completed.

### 2. Preserve Streaming Across Every Hop

Configure a supported API Gateway REST API proxy integration with response transfer mode **STREAM**. For a Lambda integration, use the streaming invocation path and a response-streaming handler. The handler should emit chunks as they arrive. Verify that any reverse proxy and the client also consume the response incrementally.

For a browser sending a POST request with a JSON body, the client can use fetch and read the response stream. With SSE framing, the server can send named events such as delta, complete, and error. Keep a partial frame in a buffer until its delimiter arrives. A network chunk can contain half an event or several events.

### 3. SSE vs. WebSocket APIs

**SSE:** The agent submits one question and reads a progressively generated answer over HTTP. This is a good fit for one-way delivery. The browser’s native EventSource interface uses GET, so a POST-based chat client needs a compatible stream reader or a separate subscription endpoint.

**WebSockets:** The agent can interrupt generation, send control messages, and receive updates from multiple jobs over one persistent connection. With API Gateway WebSocket APIs, store the connection ID against the authorized session and send updates through the management API. Remove stale connections when delivery fails.

**Exam Tip:** Seeing text appear character by character tells you that delivery is incremental. Look for a requirement for two-way communication over the same connection before choosing WebSockets.

## Token Limit Management: Requests per Second vs. Tokens per Tenant

Two customers each submit ten requests per minute. Customer A uses 500 tokens per request. Customer B submits a long case history and uses 12,000 tokens per request. Both generate the same request rate, but Customer B consumes **24 times as many tokens**.

![User requests pass through an API Gateway usage plan before a real-time token counter is checked.](images/quotas.png)

### 1. Traffic Management with API Gateway Usage Plans

Configure rate and burst targets to absorb spikes and use per-key quotas for consumption plans. These controls operate on requests and are applied on a best-effort basis. They cannot enforce a strict token allowance. Also distinguish the application’s tenant allowance from Bedrock service quotas and the selected model’s context window.

### 2. Real-Time Token Reservations with DynamoDB

Assume a tenant has 10,000 tokens remaining. Two requests arrive simultaneously. Each needs 3,000 input tokens and can generate up to 3,000 output tokens. If both functions read the balance before either writes it, both may proceed and commit 12,000 tokens against a 10,000-token allowance.

Use a reservation workflow for an application budget that counts input and output tokens equally.

1. **Count the input.** Assemble the complete model request, including history, system instructions, and retrieved passages. Use the Bedrock CountTokens operation where supported.
2. **Reserve capacity.** Add the maximum permitted output to the input count. Use a DynamoDB conditional update that subtracts 6,000 only if the remaining balance is at least 6,000. Record a unique reservation ID in the same transaction to handle duplicate submissions.
3. **Invoke the model.** The first request leaves 4,000 available. The second request must wait, reduce its output allowance if the contract permits, or receive a quota response.
4. **Reconcile actual usage.** If the first request generated 900 output tokens, actual consumption was 3,900. Release the unused 2,100 exactly once. The new balance is **6,100 tokens**.

If the stream breaks before usage metadata arrives, mark the reservation for reconciliation. Automatically refunding the full amount could allow the tenant to consume capacity that the model already used. For a monetary budget, price input and output separately using the applicable model rates.

## Resilience: Exponential Backoff, Jitter, and Partial Responses

At 9:00 AM, hundreds of agents open their work queues. Each browser requests a summary. Amazon Bedrock starts throttling invocations, and every client retries exactly one second later. The retry policy has recreated the original traffic spike.

![Synchronized retries cause traffic spikes. Exponential backoff with jitter spreads retries over time](images/jitter.png)

### 1. Before the First Response Chunk

For transient failures such as throttling (HTTP 429) and selected server errors (HTTP 500 or 503), use a bounded retry policy. With **exponential backoff and full jitter**, each caller selects a random delay between zero and a growing upper bound. For example, successive retry windows might be 0–200 ms, 0–400 ms, and 0–800 ms.

Start with the AWS SDK’s standard retry mode and set an attempt limit that fits the caller’s deadline. If the SDK makes three attempts and an outer workflow also makes three attempts, a single user action can produce up to nine calls. Assign responsibility for retries deliberately. A malformed request or an authorization failure requires a correction before another attempt.

### 2. After the First Response Chunk

Suppose the agent has already read “Your refund is eligible” when the stream fails. A second invocation may begin with different wording or reach a different conclusion. Appending that response to the first fragment can produce a misleading answer.

Once the server has sent HTTP headers, it cannot replace the original status with a new HTTP error. If the channel remains available, send a terminal error event with a request ID. The client should mark the answer as incomplete when the connection closes without a completion event. A fresh attempt gets a new response ID and replaces the incomplete text.

**Exam Tip:** Protect any downstream action, such as issuing a refund, with an idempotency key. Keep business actions separate from displaying generated text.

## Timeout Management: When Should You Decouple the Request?

![An API Gateway timeout at 29 seconds can precede the Lambda timeout of 15 minutes.](images/timeout.png)

A developer increases the Lambda timeout to 15 minutes, but the client still receives a gateway timeout after 29 seconds. The function later finishes successfully. Which timeout did the developer actually change?

The client, intermediate proxies, API Gateway integration, Lambda function, and SDK all have independent deadlines. A common buffered REST API configuration uses a 29-second integration timeout. Regional and private REST APIs can support higher integration timeout quotas. Supported streaming REST API integrations can stream for up to 15 minutes, subject to idle timeouts and other limits along the path.

Streaming helps when the client can use incremental output. If a supervisor requests a consolidated report across 2,000 cases and needs the final document tomorrow, keeping an HTTP connection open adds little value.

### Asynchronous Processing with Amazon SQS and AWS Lambda

1. The client submits a report request with an idempotency key. The API records a job ID and queues the work in Amazon SQS before returning **HTTP 202 Accepted** with a status URL.
2. A worker processes the job and writes the report to a private Amazon S3 location. For large inputs, pass a reference to the object through the queue.
3. The worker updates the job record in DynamoDB. The client polls the authorized status endpoint, or a completion event triggers a notification through Amazon EventBridge and Amazon SNS.
4. Configure the visibility timeout for the processing window, make duplicate deliveries safe, and route repeatedly failing messages to a dead-letter queue.

For a multi-stage job that may exceed a single Lambda invocation, use AWS Step Functions to coordinate bounded units of work. A client reconnecting after a network failure can retrieve the existing job by ID.

## Response Caching: When Is It Safe to Reuse an Answer?

![API Gateway caches exact matches. An ElastiCache semantic cache can match related questions.](images/cache.png)

**Exact-match caching:** A public help page repeatedly requests the same approved return policy by country, language, and policy version. A buffered REST API method can use API Gateway stage caching with those parameters in the cache key and a suitable time to live (TTL). API Gateway endpoint caching is unavailable for streamed responses.

**Semantic caching:** “How do I return a laptop?” and “What is the procedure for sending my notebook back?” may have the same answer. The application can generate an embedding and perform a vector similarity search in a compatible Amazon ElastiCache for Valkey deployment. Restrict candidates to the authorized tenant, product, language, and knowledge version before accepting a match. Calibrate the similarity threshold with real examples.

**Where this breaks:** “Can I return my laptop?” and “Can I return my engraved laptop?” can be very close in vector space. One word may change the policy. For eligibility decisions, retrieve current order details and evaluate the applicable rules. Cache the public policy separately from the personalized decision.

## Observability: Measuring the First Token and the Last Token

![An alarm threshold signals that consumption is approaching a quota.](images/monitoring.png)

Amazon Bedrock publishes runtime metrics to Amazon CloudWatch. Start with **InputTokenCount**, **OutputTokenCount**, **InvocationLatency**, **TimeToFirstToken** for streaming operations, and **InvocationThrottles**. Add application measurements for the first text rendered in the browser and the final completion event.

Revisit our opening example. The following timestamps are relative to the same user action.

| Observation                          | Elapsed time | Interpretation                                   |
| ------------------------------------ | ------------ | ------------------------------------------------ |
| Lambda receives the first text delta | 0.8 s        | Model output is available                        |
| Lambda writes the first chunk        | 0.9 s        | The handler forwards it promptly                 |
| Browser renders the first text       | 18.0 s       | Inspect buffering between the handler and the UI |
| Browser renders the final text       | 18.1 s       | Almost the entire answer arrived together        |

If Lambda instead writes its first chunk at 18 seconds, inspect the handler first. The same user symptom points to two different fixes depending on the timestamp you collect.

Log the request ID, model ID, pseudonymous tenant identifier, token counts, retry count, and stop reason. Use CloudWatch Logs Insights to correlate slow requests without routinely logging raw prompts. Configure alarms for sustained throttling and rising p95 time to first token. Use tagged application inference profiles for cost attribution and the DynamoDB reservation record for admission decisions.

## End-to-End Architecture: A Resilient GenAI API on AWS

![Client, API Gateway validation, Lambda retry controls, and Bedrock ConverseStream.](images/request-flow.png)

Follow a single request from the agent’s browser to the model and back.

* **Amazon API Gateway** authenticates the caller through an authorizer, validates the payload, and applies request throttling.
* **AWS Lambda** loads authorized context, checks whether an approved cached answer can be reused, and reserves tokens in DynamoDB on a cache miss. The token gate in the diagram represents the admission policy at the API boundary. Lambda performs the conditional write.
* **Amazon Bedrock** generates the answer. Lambda forwards text deltas, handles interruptions, and reconciles the reservation using final usage metadata.
* **The client** displays partial output, recognizes completion, and offers a fresh attempt if the answer is interrupted. Background reports follow the separate SQS workflow.

## Comparison Matrix: Choosing an FM API Integration Pattern

| Business requirement               | Recommended pattern              | Key decision                                   |
| ---------------------------------- | -------------------------------- | ---------------------------------------------- |
| Validate a complete JSON result    | Buffered REST response           | Validate before exposing any output            |
| Display text as it is generated    | REST proxy streaming with SSE    | Preserve incremental delivery across every hop |
| Exchange live control messages     | API Gateway WebSocket API        | Maintain connection and session state          |
| Complete work after disconnect     | SQS, worker, and job status API  | Return a durable job ID                        |
| Limit bursts by consumer           | API Gateway usage plan           | Measure requests per unit of time              |
| Enforce a tenant token allowance   | Conditional DynamoDB reservation | Account for concurrent invocations             |
| Reuse approved paraphrased answers | Scoped semantic cache            | Verify permissions and freshness               |

## Practice Exam Questions for AIP-C01

Choose the best answer for each scenario.

### Question 1

A company uses a Regional API Gateway REST API with a Lambda proxy integration. Lambda receives Bedrock text deltas immediately but returns a single JSON object after generation ends. The browser must display each part as soon as it becomes available. The company wants to keep the existing REST API. Which solution meets these requirements?

**A)** Increase the Lambda timeout and return the same JSON object.

**B)** Configure the proxy integration for response streaming, forward deltas from a streaming Lambda handler, and read them incrementally in the browser.

**C)** Move the application to a WebSocket API and send the complete response in one frame.

**D)** Enable API Gateway caching on the existing method with a shorter TTL.

### Question 2

A SaaS provider must prevent concurrent requests from exceeding a tenant’s monthly token allowance. Requests vary widely in length. Which design enforces the allowance before inference?

**A)** Set a monthly API key quota equal to the number of allowed tokens.

**B)** Create a CloudWatch alarm on OutputTokenCount and disable the API key when it fires.

**C)** Read the remaining balance from DynamoDB, invoke the model, and subtract actual usage afterward.

**D)** Atomically reserve input plus maximum output tokens in DynamoDB before invocation and reconcile the reservation after completion.

### Question 3

A support application displays the first half of a generated answer. The upstream model stream then fails while the browser connection remains open. The company must prevent users from mistaking a partial response for a complete recommendation. What should the application do?

**A)** Send a terminal error event, flag the response as incomplete, and offer a new attempt with a distinct response ID.

**B)** Invoke the model again with the same prompt and append the new output to the visible response.

**C)** Replace the HTTP 200 status already sent to the browser with HTTP 503.

**D)** Cache the partial answer and emit the usual completion event.

### Question 4

A reporting application generates summaries in four to eight minutes. Users frequently close the browser and return later. Submitting the same request twice must not create two reports. Which architecture best meets these requirements?

**A)** Increase the integration timeout and hold one connection open per report.

**B)** Send a heartbeat every five seconds over SSE and keep the report only in Lambda memory.

**C)** Persist a job keyed by tenant and idempotency key, queue it in Amazon SQS, return HTTP 202 with a job ID, and store the completed report in Amazon S3.

**D)** Use a WebSocket connection ID as the only identifier for the report.

### Question 5

At the top of each hour, thousands of clients trigger model invocations. A subset receives HTTP 429 before any output is sent. All clients currently wait exactly one second and retry. Throttling spikes recur at one-second intervals. Which change most directly addresses this behavior?

**A)** Double the fixed delay for all callers.

**B)** Apply bounded exponential backoff with full jitter and stop when the remaining request deadline cannot accommodate another attempt.

**C)** Retry at the browser, Lambda, and workflow layers independently with identical policies.

**D)** Increase the maximum output token limit on each request.

## Detailed Answer Key and Explanations

### Question 1 Answer Key

**Correct Answer: B**

**Why It Is Correct:** Every component on the response path can now deliver data before generation ends. The existing REST API remains in place.

**Why Other Options Are Incorrect:**

* **A:** A longer timeout allows more processing time but leaves the response buffered.
* **C:** This replaces the REST interface and still delays the first visible text until generation finishes.
* **D:** A cache miss still waits for the complete answer. Caching cannot turn a buffered response into a stream.

### Question 2 Answer Key

**Correct Answer: D**

**Why It Is Correct:** A conditional write admits a request only while sufficient unreserved capacity exists. Reconciliation releases unused capacity.

**Why Other Options Are Incorrect:**

* **A:** Usage plans count requests. A single request can consume thousands of tokens.
* **B:** The alarm observes consumption after it occurs and omits input tokens.
* **C:** Concurrent callers can read the same balance and overspend before either updates it.

### Question 3 Answer Key

**Correct Answer: A**

**Why It Is Correct:** The client receives an explicit failure signal and can separate the interrupted answer from a fresh generation.

**Why Other Options Are Incorrect:**

* **B:** The next generation may repeat or contradict earlier text. A new invocation does not resume at the failed byte.
* **C:** After the response headers have been committed, an application must communicate the error within the stream or close it.
* **D:** A completion event would incorrectly label the partial response as final and allow future cache hits to repeat it.

### Question 4 Answer Key

**Correct Answer: C**

**Why It Is Correct:** The durable record identifies repeat submissions. An idempotent worker can handle redelivery, and the authorized caller can retrieve the result later.

**Why Other Options Are Incorrect:**

* **A:** A longer deadline does not provide durable status or suppress duplicate submissions.
* **B:** A heartbeat may keep a connection active, but transient memory cannot provide a reliable result after disconnection.
* **D:** A reconnect can create a new connection ID. The report needs an identity independent of the connection.

### Question 5 Answer Key

**Correct Answer: B**

**Why It Is Correct:** Randomized delays distribute retries across a widening interval. The attempt cap and deadline bound the additional load.

**Why Other Options Are Incorrect:**

* **A:** The next spike moves to a different time, but the callers remain synchronized.
* **C:** Nested policies multiply attempts and can increase contention during an outage.
* **D:** An increased output allowance does not distribute retries and may increase capacity requirements.

## AIP-C01 Exam Quick-Review Checklist

![Exam tips on bidirectional streaming, integration deadlines, and real-time tenant quotas.](images/exam-tips.png)

* **First token delayed?** Compare the first model delta, the first handler write, and the first browser render.
* **One-way updates or bidirectional control?** Choose HTTP streaming or WebSockets according to the interaction.
* **Strict tenant allowance?** Reserve tokens atomically before inference and reconcile actual usage afterward.
* **Transient failure?** Check whether output has already reached the user before retrying.
* **Long-running work?** Use a durable job ID when processing must survive a disconnect.
* **Cache hit?** Verify authorization, policy version, and whether a small wording change affects the answer.

## Conclusion

![Validate requests early, stream responses for faster feedback, and use jitter and fallback models.](images/principles.png)

The support agent in our opening scenario waited 18 seconds because the application held the first word until it had the last one. The fix was to forward each text delta through the entire response path. For the supervisor’s report, the right solution was to let the caller disconnect and retrieve the finished document later.

That is the design decision behind **Skill 2.5.1**. Start with what the caller can safely use, decide how much work the tenant can authorize, and define what the application will do if generation stops halfway through an answer.
