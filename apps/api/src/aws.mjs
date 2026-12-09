// What the function asks AWS for (lambda.mjs), through the AWS SDK its runtime carries: the stage's settings, read
// from its SSM parameters, and the count a limit keeps, in its DynamoDB table. Nothing here is the handler's: the
// tests give it stand-ins.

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
