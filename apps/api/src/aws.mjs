// What the function asks AWS for (lambda.mjs), through the AWS SDK its runtime carries: the stage's settings, read
// from its SSM parameters; the count a limit keeps, in its DynamoDB table; and a person's feedback, an item of its
// feedback table and its screenshots objects of its feedback bucket. Nothing here is the handler's: the tests give it
// stand-ins, and what is kept where is feedback.mjs's (`feedbackStore`), which these two only write.

/**
 * The stage's settings: every parameter under `path` (`/texttocad-api/<stage>/`), by the name after it, decrypted.
 * @param {string} path
 * @returns {Promise<Record<string, string>>}
 */
export async function readSettings(path) {
  const { SSMClient, GetParametersByPathCommand } = await import('@aws-sdk/client-ssm');
  const client = new SSMClient({});
  const read = {};
  let next;
  do {
    const page = await client.send(new GetParametersByPathCommand({ Path: path, WithDecryption: true, NextToken: next }));
    for (const { Name, Value } of page.Parameters ?? []) read[Name.slice(path.length)] = Value;
    next = page.NextToken;
  } while (next);
  return read;
}

/**
 * A counter over the stage's limits table (`id`, its count `n`, and `expires`, which DynamoDB deletes it by): one
 * more under `id` unless it already holds `limit`, in one conditional write, so every instance counts together.
 * @param {string} table
 * @returns {Promise<{ count(id: string, limit: number, expires: number): Promise<boolean> }>}
 */
export async function tableCounter(table) {
  const { DynamoDBClient, UpdateItemCommand } = await import('@aws-sdk/client-dynamodb');
  const client = new DynamoDBClient({});
  return {
    async count(id, limit, expires) {
      try {
        await client.send(new UpdateItemCommand({
          TableName: table,
          Key: { id: { S: id } },
          UpdateExpression: 'ADD #n :one SET #expires = :expires',
          ConditionExpression: 'attribute_not_exists(#n) OR #n < :limit',
          ExpressionAttributeNames: { '#n': 'n', '#expires': 'expires' },
          ExpressionAttributeValues: { ':one': { N: '1' }, ':limit': { N: String(limit) }, ':expires': { N: String(expires) } },
        }));
        return true;
      } catch (error) {
        if (error?.name === 'ConditionalCheckFailedException') return false;
        throw error;
      }
    },
  };
}

/**
 * The stage's feedback table (template.yaml: `Feedback`) as `feedbackStore` writes it: `put` writes one report's
 * item, each field a string or, where not given, null, and never over an item already kept under its id.
 * @param {string} table
 * @returns {Promise<{ put(item: Record<string, string | null>): Promise<void> }>}
 */
export async function feedbackTable(table) {
  const { DynamoDBClient, PutItemCommand } = await import('@aws-sdk/client-dynamodb');
  const client = new DynamoDBClient({});
  return {
    async put(item) {
      const Item = Object.fromEntries(Object.entries(item).map(([name, value]) => [name, value === null ? { NULL: true } : { S: String(value) }]));
      await client.send(new PutItemCommand({ TableName: table, Item, ConditionExpression: 'attribute_not_exists(id)' }));
    },
  };
}

/**
 * The stage's feedback bucket (template.yaml: `FeedbackFiles`) as `feedbackStore` writes it: `put` writes one
 * screenshot under its key, with its type; `delete` takes away the ones a report that was not kept had written.
 * @param {string} bucket
 * @returns {Promise<{ put(key: string, bytes: Uint8Array, type: string): Promise<void>, delete(keys: string[]): Promise<void> }>}
 */
export async function feedbackBucket(bucket) {
  const { S3Client, PutObjectCommand, DeleteObjectCommand } = await import('@aws-sdk/client-s3');
  const client = new S3Client({});
  return {
    async put(key, bytes, type) {
      await client.send(new PutObjectCommand({ Bucket: bucket, Key: key, Body: bytes, ContentType: type }));
    },
    async delete(keys) {
      for (const key of keys) await client.send(new DeleteObjectCommand({ Bucket: bucket, Key: key }));
    },
  };
}
