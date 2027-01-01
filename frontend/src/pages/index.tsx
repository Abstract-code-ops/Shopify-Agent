import Head from "next/head";
import Chat from "@/components/chat";

export default function Home() {
  return (
    <>
      <Head>
        <title>Shopping assistant</title>
        <meta name="viewport" content="width=device-width, initial-scale=1" />
      </Head>
      <Chat />
    </>
  );
}
